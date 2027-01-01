# SPDX-License-Identifier: GPL-3.0-or-later
"""Applying an album's proposal, and putting albums back, in a worker (Phase 6: M2, M3,
M7, M8, M9; decisions 0004, 0006, 0018 and 0023).

Before anything is written, the whole album is checked: its files are as they were
when it was matched, each can be written safely, and no new name is taken. Then each
change is handed to the service as an undo record first, and made second. If a change
fails half way through an album, what was already changed is put back, so an album is
applied whole or not at all.
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import itertools
import logging
import os
import re
import stat
import struct
import threading
import time
import unicodedata
from collections import Counter, defaultdict
from collections.abc import (
    Callable,
    Collection,
    Container,
    Iterable,
    Iterator,
    Mapping,
    Sequence,
)
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from functools import partial
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import Any, BinaryIO

import mutagen
from mediafile import Image, ImageType, MediaFile, UnreadableFileError
from mutagen.mp4 import MP4

from . import (
    along,
    beside,
    copying,
    covering,
    credits,
    in_place,
    lists,
    matching,
    mend,
    several,
    undoing,
    writing,
)
from .away import away, says
from .came import UNKNOWN
from .came import missing as gone_from_it
from .listing import COVER_NAMES as PLAYED_COVERS
from .listing import IMAGES, as_told, cover_file, left_out, legible
from .media import as_it_is, tagged
from .scan import read_file
from .slots import SlotClient
from .slots import in_turn as _alone
from .tags import remove_old
from .undo import AGAIN

# The Cover Art Archive's front cover, at 1200 and else 500 pixels, the sizes it makes
# (musicbrainz.org/doc/Cover_Art_Archive/API, read 15 December 2026).
FRONT = "https://coverartarchive.org/release/{}/front-{}"
_CAA_RELEASE = re.compile(r"^https?://coverartarchive\.org/release/([0-9a-f-]{36})/")
SIZES = (1200, 500)
# A cover is used when its shorter side is at least this many pixels and its sides
# differ by no more than this share of the longer one.
MIN_SIDE = 500
SQUARE = 0.05


log = logging.getLogger(__name__)


class Refused(Exception):
    """The album can't be applied as it stands; nothing was written. code: why, as the
    screens and the log group it (jobs.WHY); at: the library's folder in the way, if one is."""

    def __init__(self, why: str, code: str = "names", at: str = "") -> None:
        super().__init__(why)
        self.code, self.at = code, at


def _same(a: Any, b: Any) -> bool:
    def norm(value: Any) -> Any:
        if value is None or value == "" or value == 0 or value == []:
            return None
        if isinstance(value, list | tuple):
            return [str(v) for v in value]
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        return str(value)

    return bool(norm(a) == norm(b))


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(writing.CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def dimensions(data: bytes) -> tuple[int, int] | None:
    """A JPEG's or PNG's width and height, from its header."""
    if data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
        width, height = struct.unpack(">II", data[16:24])
        return int(width), int(height)
    if data[:2] != b"\xff\xd8":
        return None
    pos = 2
    while pos + 9 <= len(data):
        if data[pos] != 0xFF:
            return None
        marker = data[pos + 1]
        if marker == 0xFF:
            pos += 1
            continue
        if marker in (0x01, 0xD8) or 0xD0 <= marker <= 0xD7:
            pos += 2
            continue
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            height, width = struct.unpack(">HH", data[pos + 5 : pos + 9])
            return int(width), int(height)
        pos += 2 + int.from_bytes(data[pos + 2 : pos + 4], "big")
    return None


def dimensions_in(f: BinaryIO) -> tuple[int, int] | None:
    """A picture file's width and height, as dimensions() has them. Where a JPEG holds more
    notes than the start of the file does (some programs keep every document a picture was
    made of in it, megabytes), its parts are walked by their own lengths: the picture is
    there all the same."""
    f.seek(0)
    head = f.read(262144)
    if (size := dimensions(head)) is not None or head[:2] != b"\xff\xd8" or len(head) < 262144:
        return size
    pos = 2
    for _ in range(4096):
        f.seek(pos)
        part = f.read(9)
        if len(part) < 4 or part[0] != 0xFF:
            return None
        marker = part[1]
        if marker == 0xFF:
            pos += 1
        elif marker in (0x01, 0xD8) or 0xD0 <= marker <= 0xD7:
            pos += 2
        elif 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            if len(part) < 9:
                return None
            height, width = struct.unpack(">HH", part[5:9])
            return int(width), int(height)
        else:
            pos += 2 + int.from_bytes(part[2:4], "big")
    return None


def cover_rules(data: bytes) -> str:
    """Why a cover isn't used, or '' when it is."""
    size = dimensions(data)
    if size is None:
        return "isn’t a JPEG or PNG image"
    width, height = size
    if min(width, height) < MIN_SIDE:
        return f"is {width} × {height} pixels, smaller than {MIN_SIDE}"
    if abs(width - height) > SQUARE * max(width, height):
        return f"is {width} × {height} pixels, not square"
    return ""


def cover_trouble(data: bytes) -> str:
    """Why a cover isn't used, short, or '' when it is: for what a run says of the albums it
    found a picture for and didn't use."""
    size = dimensions(data)
    if size is None:
        return "file isn’t a JPEG or PNG image"
    width, height = size
    if min(width, height) < MIN_SIDE:
        return f"{min(width, height):,} px, too small"
    if abs(width - height) > SQUARE * max(width, height):
        return f"{width:,} × {height:,} px, not square"
    return ""


# Where covers from fanart.tv and TheAudioDB are served (Phase 15).
COVER_HOSTS = ("assets.fanart.tv", "theaudiodb.com")
NAMES = {"caa": "The Cover Art Archive", "fanart": "fanart.tv", "theaudiodb": "TheAudioDB"}


def _release_of(chosen: Mapping[str, Any], release: str | None) -> str | None:
    """The release a chosen cover is the front of: the one it was found for, which its
    address names too for a cover found before that was kept; else the album's."""
    named = _CAA_RELEASE.match(str(chosen.get("url") or ""))
    return str(chosen.get("release") or "") or (named[1] if named else None) or release


def fetch_cover(
    release: str | None,
    slots: SlotClient,
    user_agent: str,
    chosen: Mapping[str, Any] | None = None,
) -> tuple[bytes | None, str]:
    """The chosen cover by the rules, or why there is none: the picture that was looked at
    when it was chosen, as it was kept; else fanart.tv's or TheAudioDB's from its address, else
    the release's front cover from the Cover Art Archive."""
    if (data := covering.staged(chosen)) is not None and not cover_rules(data):
        return data, ""
    covering.prepare(slots, user_agent)  # every request waits its turn and names the curator
    session = matching._session()
    source = str((chosen or {}).get("source") or "caa")
    url = str((chosen or {}).get("url") or "")
    if source in ("fanart", "theaudiodb") or ((chosen or {}).get("direct") and url):
        hosts = COVER_HOSTS if source != "caa" else covering.CAA_HOSTS
        host = url.split("/")[2] if url.startswith("https://") else ""
        if not any(host == h or host.endswith("." + h) for h in hosts):
            return (
                None,
                f"{NAMES[source]}’s cover isn’t on its own servers; the files keep what they have.",
            )
        response = session.get(url, timeout=60)
        if response.status_code == 404:
            return (
                None,
                f"{NAMES[source]} has no such cover any more; the files keep what they have.",
            )
        if response.status_code != 200:
            raise matching.Failed(f"{NAMES[source]} answered HTTP {response.status_code}")
        why = cover_rules(response.content)
        if why:
            return None, f"{NAMES[source]}’s cover {why}; the files keep what they have."
        return response.content, ""
    of = _release_of(chosen or {}, release)
    if not of:
        return None, "Its files name no MusicBrainz release, which covers are found by."
    for size in SIZES:
        response = session.get(FRONT.format(of, size), timeout=60)
        if response.status_code == 404:
            continue
        if response.status_code != 200:
            raise matching.Failed(f"The Cover Art Archive answered HTTP {response.status_code}")
        why = cover_rules(response.content)
        if why:
            return None, f"The Cover Art Archive’s cover {why}; the files keep what they have."
        return response.content, ""
    return None, "The Cover Art Archive has no front cover for this release."


# The cover files the curator writes; any of them may be in an album's folder already.
COVER_NAMES = frozenset({"cover.jpg", "cover.jpeg", "cover.png"})


def cover_name(data: bytes) -> str:
    return "cover.png" if data[:8] == b"\x89PNG\r\n\x1a\n" else "cover.jpg"


class Album:
    """One album's changes, each kept as an undo record before it is made."""

    def __init__(
        self,
        subject: str,
        params: Mapping[str, Any],
        slots: SlotClient,
        around: Around | None = None,
    ) -> None:
        self.slots = slots
        # The folders it leaves and goes to, which it holds while its files are on their way.
        self.around = around or Around(slots)
        self.base = {"job": params["job"], "library": params["library"], "folder": subject}
        # The library's folder, where its albums are renamed in it.
        self.root = Path(params["root"]) if params.get("mode") == "inplace" else None
        self.sent: set[str] = set()
        self.done: list[dict[str, Any]] = []  # newest last
        self.images: dict[str, bytes] = {}
        # Lyrics files carried with their tracks (Phase 17), left out of the album's extras.
        self.sidecars: set[Path] = set()
        # What else went along from its folder, by where it was.
        self.went: set[Path] = set()
        # Files are copied several at once, each with a record of its own (copying.py).
        self._keeping = threading.Lock()
        # What copying took, for the job's end in the log: bytes, and seconds of each part.
        self.took: dict[str, float] = defaultdict(float)
        self.roots = _roots(params)
        # Files another user put there that are the curator's own since they were written anew.
        self.owners = 0

    def keep(
        self,
        action: str,
        before: Path | None,
        after: Path | None,
        detail: dict[str, Any],
        packed: writing.Packed | None = None,
        pieces: Mapping[str, bytes] | None = None,
    ) -> dict[str, Any]:
        pieces = dict(pieces or {})
        with self._keeping:
            return self._kept(action, before, after, detail, packed, pieces)

    def _kept(
        self,
        action: str,
        before: Path | None,
        after: Path | None,
        detail: dict[str, Any],
        packed: writing.Packed | None,
        pieces: dict[str, bytes],
    ) -> dict[str, Any]:
        record = self._record(action, before, after, detail, packed, pieces)
        record["id"] = self.slots.call("undo.keep", record)
        self.sent.update(pieces)
        record.update(state="kept", images=None)
        self.done.append(record)
        return record

    def _record(
        self,
        action: str,
        before: Path | None,
        after: Path | None,
        detail: dict[str, Any],
        packed: writing.Packed | None,
        pieces: dict[str, bytes],
    ) -> dict[str, Any]:
        self.images.update(pieces)
        return {
            **self.base,
            "action": action,
            "path_before": str(before) if before else None,
            "path_after": str(after) if after else None,
            "detail": detail | ({"cuts": packed.cuts} if packed else {}),
            "head": packed.head if packed else None,
            "tail": packed.tail if packed else None,
            "pages": packed.pages if packed else None,
            "uses": sorted(pieces),
            "images": {k: v for k, v in pieces.items() if k not in self.sent},
        }

    @contextlib.contextmanager
    def written_anew(self, source: Path, dest: Path) -> Iterator[None]:
        """Counts a file that has another owner afterwards: a new file in the place of another
        user's is the curator's, unless the service may give files away (same_owner)."""
        was = source.stat().st_uid
        yield
        self.owners += dest.stat().st_uid != was

    def spent(self, on: str, since: float) -> None:
        """Seconds of an album's writing, for the job's end in the log."""
        with self._keeping:
            self.took[on] += time.monotonic() - since

    def keep_all(self, changes: Sequence[tuple[dict[str, Any], in_place.Change]]) -> None:
        """The old tags of several of its files, kept together before any is written into."""
        records = []
        for p, change in changes:
            packed, pieces = writing.pack(
                change.head, change.tail, list(change.images), change.head[:4] == b"OggS"
            )
            detail = {**change.detail(), "to": str(p["dest"])}
            with self._keeping:
                records.append(self._record("tags", p["source"], None, detail, packed, pieces))
                self.sent.update(pieces)
        for record, number in zip(records, self.slots.call("undo.keep_all", records), strict=True):
            record.update(id=number, state="kept", images=None)
            self.done.append(record)

    def written_all(self, records: Sequence[dict[str, Any]]) -> None:
        """Files written into where they are."""
        told = [{"id": r["id"], "path_after": r["path_before"], "detail": {}} for r in records]
        self.slots.call("undo.written_all", told)
        for record in records:
            record.update(state="written", path_after=record["path_before"])

    def goes_across(self, record: dict[str, Any]) -> None:
        """Its file is about to go to another disk, where a stop may leave it in both places."""
        self.slots.call("undo.across", record["id"])
        record["detail"] = record["detail"] | {"across": True}

    def coming(self, files: Sequence[tuple[Path, Path]], first: bool = False) -> None:
        """Files about to be copied, each what it is of and its place (copying.Coming)."""
        told = [[str(dest), str(source)] for source, dest in files]
        whose = {"job": self.base["job"], "folder": self.base["folder"]}
        self.slots.call("undo.making", {**whose, "files": told, "first": first})

    def copied(self, dest: Path, found: dict[str, Any]) -> None:
        """A copy checked, and about to get its name: its record says all an undo needs."""
        self.written(self.keep("copy", None, dest, found), dest, {})

    def folder(self, folder: Path) -> None:
        """A folder made, and those it is in that aren't there."""
        for each in [f for f in (*reversed(folder.parents), folder) if not f.exists()]:
            made = self.keep("folder", None, each, {"made": True})
            writing.make_folder(each)
            writing.settled(each.parent)
            self.written(made, each, {})

    def not_made(self, records: Sequence[dict[str, Any]]) -> None:
        """Records of changes that weren't made after all: closed, so that no undo of them
        touches what is there."""
        told = [{"id": r["id"], "outcome": "undone", "note": None} for r in records]
        self.slots.call("undo.marked", told)
        self.done = [r for r in self.done if not any(r is one for one in records)]

    def written(self, record: dict[str, Any], after: Path, detail: dict[str, Any]) -> None:
        if record["detail"].get("across"):
            detail = {**detail, "across": False}  # it is there, and in one place
        self.slots.call(
            "undo.written", {"id": record["id"], "path_after": str(after), "detail": detail}
        )
        record.update(state="written", path_after=str(after))
        record["detail"] = record["detail"] | detail


def _beside(plan: list[dict[str, Any]], top: Path, target: Path, aside: bool, alone: bool) -> None:
    """A folder beside the one that is there already (top), for another edition of its album
    or as the user asked; else the album stays where it is, and says why."""
    where = top.relative_to(target).as_posix()
    there = beside.others(top, ())
    mine = beside.about(plan[0]["source"], plan[0]["tags"])
    theirs = beside.about(there[0]) if there else {"release": "", "edition": "", "format": ""}
    one, other = mine["release"], theirs["release"]
    if not alone or not (aside or (one and other and one != other)):
        why = (
            f"The same release is already in the library, in {where}"
            if one and one == other
            else f"{where} is already in the library"
        )
        raise Refused(
            f"{why}, so the album stays where it is. Nothing was written.", "there", where
        )
    _into(plan, beside.name(top, mine, theirs))


def _joins(
    plan: list[dict[str, Any]], target: Path, elsewhere: Sequence[str], like: Sequence[str] = ()
) -> bool:
    """The library has this album's release already, in the folder it is to get or in another
    (elsewhere), and none of the tracks to write is there: they go into that folder, whatever
    it is called, as the rest of an album that came in parts. Some of them are there and some
    aren't: the user is asked, as nothing may be put over what is there. All are: that is
    _beside's and _the_same_elsewhere's to say. Whether it was done."""
    tops = {p["dest"].parent for p in plan}
    if len(tops) != 1:
        return False
    [top] = tops
    mine = [beside.about(p["source"], p["tags"]) for p in plan]
    release = mine[0]["release"]
    if not release or any(m["release"] != release for m in mine):
        return False
    key = writing.alike
    folders = {top: None, **{target / f: None for f in (*elsewhere, *like)}}
    for folder in sorted(folders, key=lambda f: (key(str(f)) != key(str(top)), str(f))):
        if folder == target or not folder.is_dir():
            continue
        there = beside.others(folder, [p["source"] for p in plan])
        have = beside.have(mine, [beside.about(path) for path in there])
        if have is None:
            continue
        where = folder.relative_to(target).as_posix()
        if have == 0:
            if folder != top:
                _into(plan, folder)
            return True
        if have < len(mine):
            raise Refused(
                f"The library has this release, in {where}, without "
                f"{len(mine) - have} of these tracks. Nothing was written.",
                "there",
                where,
            )
        if folder not in elsewhere and folder != top:
            # Named by no release: the index's word for it is only that it names none.
            raise Refused(
                f"The same release is already in the library, in {where}, so the album stays "
                "where it is. Nothing was written.",
                "there",
                where,
            )
        return False
    return False


def _the_same_elsewhere(
    plan: Sequence[dict[str, Any]], target: Path, elsewhere: Sequence[str]
) -> None:
    """The library has the album's release already, in a folder of another name: the album
    stays where it is, as it does for one in a folder of that name (_beside)."""
    tops = {p["dest"].parent for p in plan}
    if len(tops) != 1:
        return
    top = _folder_of(target, tops.pop())
    key = writing.alike
    there = [f for f in elsewhere if (target / f).is_dir() and beside.others(target / f, ())]
    for f in there:
        if (
            key(f) == key(top)
            or key(top).startswith(f"{key(f)}/")
            or key(f).startswith(f"{key(top)}/")
        ):
            return  # that folder, or a disc of it, which is _beside's to say
    if there:
        raise Refused(
            f"The same release is already in the library, in {there[0]}, so the album stays "
            "where it is. Nothing was written.",
            "there",
            there[0],
        )


def _into(plan: Sequence[dict[str, Any]], folder: Path) -> None:
    for p in plan:
        p["dest"] = folder / p["dest"].name


def _looked_again(root: Path, subject: str, albums: Sequence[list[dict[str, Any]]]) -> None:
    """Whether another album's music is in the folder each is to get, once more just before it
    is written there: that came since the names were worked out, another job renaming a copy of
    the album at the same moment (review of release candidate 31). This one goes beside it."""
    for plan in albums:
        tops = {p["dest"].parent for p in plan}
        if len(tops) != 1 or (top := _folder_of(root, tops.pop())) == subject:
            continue
        mine = [p["source"] for p in plan]

        def says(plan: list[dict[str, Any]] = plan) -> list[dict[str, str]]:
            return [beside.about(p["source"], p["tags"]) for p in plan]

        new = beside.on_the_disk(root, top, subject, mine, says)
        if new != top:
            _into(plan, root / new)


def _side_by_side_again(albums: Sequence[list[dict[str, Any]]], target: Path) -> None:
    """Two copies of one album in one folder (twice.py), or two albums whose names ask for one
    folder: the first gets it, the others one beside it."""
    given: dict[Path, dict[str, str]] = {}
    for plan in albums:
        tops = {p["dest"].parent for p in plan}
        if len(tops) != 1:
            continue
        [top] = tops
        mine = beside.about(plan[0]["source"], plan[0]["tags"])
        if top in given and top != target:
            top = beside.name(top, mine, given[top], given)
            _into(plan, top)
        given[top] = mine


def _again(edited: bool) -> str:
    return "was edited. Edit it again." if edited else "was identified. Identify it again."


def _plan(
    root: Path,
    target: Path,
    subject: str,
    changes: list[dict[str, Any]],
    copy: bool,
    edited: bool = False,
    move: bool = False,
    several: bool = False,
    apart: bool = False,
    aside: bool = False,
    parts: Sequence[Mapping[str, Any]] = (),
    together: bool = False,
    elsewhere: Sequence[str] = (),
    like: Sequence[str] = (),
) -> list[dict[str, Any]]:
    """Each file's source, new place and tag changes, in an order where no file is
    moved onto a name another file still holds. Moved from another folder into the library,
    every file goes into its folder, and never into an album folder already there (apart),
    nor is an album copied into one when the user has them all copied: another edition of
    what is there gets a folder beside it (0108), and so does the same release (aside).
    parts: the albums of a folder of several; together: put with the files of another folder,
    as the user asked; elsewhere: the library's folders that hold this album's release, where
    it stays unless it is to go beside them (aside)."""
    here = root / subject
    plan = []
    for change in changes:
        # A track found in another album's folder comes from there (decision 0078).
        source = (root / change["folder"] if "folder" in change else here) / change["file"]
        if source.is_symlink() and not copy:
            continue  # a link to another album's file stays one, as the index leaves it out
        if not source.is_file():
            raise Refused(f"{change['file']} is gone since the album {_again(edited)}", "gone")
        if change["path"]:
            # Cut to fit: one worked out before names were (review of release candidate 31).
            dest = target / writing.fitting(change["path"]["to"])
        else:
            dest = target / subject / change["file"] if copy or move else source
        plan.append(
            {
                "key": change["file"],
                "source": source,
                "dest": dest,
                "tags": change["tags"],
                "sidecars": change.get("sidecars") or [],
                # Tags other programs left, to be cleared (decision 0056).
                "drop": change.get("drop") or [],
            }
        )
    renamed = any(change["path"] for change in changes)
    albums = [[p for p in plan if p["key"] in set(part["files"])] for part in parts] or [plan]
    if len(albums) > 1:
        _side_by_side_again(albums, target)
    if renamed and not (copy or move or apart or together):
        _looked_again(root, subject, albums)
    dests = [p["dest"] for p in plan]
    for p in plan:
        _no_file_in_the_way(p["dest"], target)
    if len(set(dests)) != len(dests):
        raise Refused("Two files would get the same name. Nothing was written.")
    # A folder holding two albums (several, decision 0077) goes into one folder each. Files
    # that keep their names stay where they are, an album's disc folders too (0076, 0079).
    if not copy and not several and renamed and len({d.parent for d in dests}) > 1:
        raise Refused("The naming template puts the album’s files in several folders.")
    joined = (
        apart and not aside and not together and not parts and _joins(plan, target, elsewhere, like)
    )
    if apart and elsewhere and not aside and not together and not joined:
        _the_same_elsewhere(plan, target, elsewhere)
    # Names without a folder put the files in the library's own, which is there.
    parents = (
        [p for p in dict.fromkeys(d.parent for d in dests) if p != target]
        if apart and not joined
        else []
    )
    # A folder with no music in it, only a cover or notes, is no album: this one goes into it.
    for parent in [
        p
        for p in parents
        if os.path.lexists(p)
        and not _only_leftovers(p)
        and (beside.others(p, ()) or _being_made(p))
    ]:
        # Each album of a folder holding two by itself (0077). One whose files would go into
        # several folders has no one folder to put beside.
        alone = several or len(parents) == 1
        _beside([p for p in plan if p["dest"].parent == parent], parent, target, aside, alone)
    taken = {p["source"] for p in plan}
    for p in plan:
        if (
            p["dest"] != p["source"]
            and p["dest"] not in taken
            and os.path.lexists(p["dest"])
            and not writing.itself(p["source"], p["dest"])
        ):
            raise Refused(
                f"{p['dest'].name} is already in {p['dest'].parent}. Nothing was written.",
                "there",
                p["dest"].parent.relative_to(target).as_posix() if copy or move else "",
            )
    ordered, pending = [], list(plan)
    while pending:
        ready = [p for p in pending if p["dest"] == p["source"] or p["dest"] not in taken]
        if not ready:
            raise Refused("The album’s files would swap names. Nothing was written.")
        for p in ready:
            ordered.append(p)
            pending.remove(p)
            taken.discard(p["source"])
            taken.add(p["dest"])
    return ordered


def _no_file_in_the_way(dest: Path, top: Path) -> None:
    """A file where a folder of the way to a new place should be: said before anything is
    written, as no folder can be made there."""
    for folder in dest.parents:
        if folder == top or folder in top.parents:
            return
        if folder.is_dir():
            return
        if os.path.lexists(folder):
            raise Refused(
                f"{folder} is a file, so no folder can be made there. Nothing was written.",
                "disk",
            )


def _check(plan: list[dict[str, Any]], copy: bool, edited: bool = False) -> None:
    """Every file is as it was when matched or edited, and can be written safely; where its
    audio is stays with it."""
    changed = [p for p in plan if p["tags"] or p.get("drop")]
    wheres = _side_by_side(lambda p: _layout(p["source"]), changed)
    for p, where in zip(changed, wheres, strict=True):
        p["where"] = where
    for p, same in zip(changed, _side_by_side(_as_it_was, changed), strict=True):
        if not same:
            raise Refused(f"{p['source'].name} changed since the album {_again(edited)}", "changed")
        # A copy none of whose tags change is made byte for byte, whatever its layout.
        if isinstance(p["where"], writing.Unsupported):
            raise Refused(
                f"{p['source'].name} can’t be written safely: {p['where']}.", "file"
            ) from p["where"]


def _as_it_was(p: Mapping[str, Any]) -> bool:
    """Whether the tags of a file that are to change are what they were."""
    if not p["tags"]:
        return True
    media = MediaFile(str(p["source"]))
    # The artist tags may hold several values, which mediafile reads one of.
    now = several.read(p["source"]) if _several(p["tags"]) else {}
    # The credits mediafile has no field for, read as they are written (0067): read
    # through mediafile they were none, so a file holding any was refused (rc.15).
    credited = (
        credits.read(p["source"]) if any(t["field"] in credits.FIELDS for t in p["tags"]) else {}
    )
    for tag in p["tags"]:
        # A mood in TXXX:MOOD (ID3v2.3) is one mediafile doesn't read.
        if tag["field"] in several.ALL and (_several(p["tags"]) or tag["field"] in several.LISTED):
            if not now:
                now = several.read(p["source"])
            values = now.get(tag["field"]) or []
            current: Any = values[0] if len(values) == 1 else (values or None)
        elif tag["field"] in credits.FIELDS:
            current = credited.get(tag["field"])
        else:
            current = tagged(media, tag["field"])
        if not _unchanged(p["source"], tag["field"], current, tag["from"]):
            return False
    return True


def _layout(path: Path) -> writing.Layout | writing.Unsupported:
    try:
        return writing.layout(path)
    except writing.Unsupported as error:
        return error


# How many of an album's files are looked at or written at once, where that is a small part of
# each: a disk that turns answers several such questions in one turn (decision 0110).
ABREAST = 6


def _side_by_side[A, B](what: Callable[[A], B], of: Sequence[A]) -> list[B]:
    """What each comes to, in their order; the first error, once all have ended."""
    if len(of) < 2:
        return [what(one) for one in of]
    with ThreadPoolExecutor(min(ABREAST, len(of)), "files") as pool:
        return [one.result() for one in [pool.submit(what, o) for o in of]]


def _unchanged(source: Path, field: str, now: Any, was: Any) -> bool:
    """Whether a tag is what it was when the album was identified or edited. Identifying reads
    through beets, which takes "Ann; Bob" in a field of several names for two of them, and a
    number too long to be one for none; and several.py leaves empty values out. Compared with
    one reading alone, files no one had touched seemed to have changed (George's log of 25
    December 2026)."""
    if _same(now, was):
        return True
    from beets.library import Item

    if isinstance(now, int) and now.bit_length() > 63:
        now = 0
    with contextlib.suppress(Exception):  # a value beets has no form for
        if _same(Item._type(field).normalize(now), was):
            return True
    if field not in several.FIELDS:
        return False
    values = several.read(source).get(field) or []
    return _same(values[0] if len(values) == 1 else values, was)


def _several(tags: list[dict[str, Any]]) -> bool:
    """Whether the artist tags of a file's changes hold, or are to hold, several values."""
    return any(
        t["field"] in several.ALL and (isinstance(t["to"], list) or isinstance(t["from"], list))
        for t in tags
    )


@contextlib.contextmanager
def _as_the_disk_said() -> Iterator[None]:
    """mutagen and mediafile say of any failure that the file can't be read. Where it was the
    disk's, such as no room left for the new tags, what the disk said is the reason."""
    try:
        yield
    except (UnreadableFileError, mutagen.MutagenError) as error:
        said: BaseException | None = error
        while said is not None and not isinstance(said, OSError):
            said = said.__cause__ or said.__context__
        # EINVAL is a place looked for in a damaged file that isn't there, not the disk.
        if said is None or said.errno in (None, errno.EINVAL):
            raise
        raise OSError(said.errno, said.strerror) from error


def _edit(
    tags: list[dict[str, Any]], cover: bytes | None, v23: bool, drop: list[str] | None = None
) -> Callable[[Path], None]:
    @_as_the_disk_said()
    def edit(copy: Path) -> None:
        media = MediaFile(str(copy), id3v23=v23)
        had = several.apart(media.mgfile.tags) if media.id3v23 else {}
        if drop:
            remove_old(media, drop)
        lists = {}
        id3_tags = getattr(media.mgfile, "tags", None)
        if any(t["field"] == "lyrics" for t in tags) and hasattr(id3_tags, "delall"):
            # One lyrics frame only: with two, Lyrion showed none (Finding 013).
            id3_tags.delall("USLT")  # type: ignore[union-attr]
        credited = {}
        for tag in tags:
            if tag["field"] in credits.FIELDS:
                # mediafile has no field for them: written once it has saved (decision 0067).
                credited[tag["field"]] = tag["to"]
            elif tag["field"] == "mood":
                # Always through several.write: an ID3v2.3 file keeps it in TXXX:MOOD.
                given = tag["to"] if isinstance(tag["to"], list) else [tag["to"]]
                lists["mood"] = [str(v) for v in given if v not in (None, "")]
            elif tag["to"] is None:
                delattr(media, tag["field"])
            elif isinstance(tag["to"], list) and tag["field"] in several.ALL:
                # mediafile writes one value; the rest follow once it has saved.
                setattr(media, tag["field"], tag["to"][0])
                lists[tag["field"]] = tag["to"]
            else:
                setattr(media, tag["field"], tag["to"])
        if cover is not None:
            # Its other pictures stay, one whose kind isn't known as well.
            others = [as_it_is(i) for i in media.images or [] if i.type != ImageType.front]
            if isinstance(media.mgfile, MP4):
                # MP4 doesn't say what a picture is of: the first is the cover, as players
                # take it, and one like the new cover needn't be there again.
                others = [i for i in others[1:] if i.data != cover]
            said = _words_of_its_own(others) if hasattr(id3_tags, "delall") else ""
            media.images = [Image(cover, desc=said, type=ImageType.front), *others]
        if media.id3v23:
            several.save_v23(media.mgfile, had)  # mediafile's own drops the sort names
        else:
            media.save()
        if lists:
            several.write(copy, lists, v23)
        if credited:
            credits.write(copy, credited, v23)
        if (cover is not None or any(t["to"] not in (None, "", []) for t in tags)) and not (
            MediaFile(str(copy)).mgfile.tags
        ):
            raise writing.NotKept("the tags written aren’t found in it")

    return edit


def _words_of_its_own(others: Sequence[Image]) -> str:
    """A description for a new front cover that none of a file's other pictures has: ID3 holds
    one picture by each, and a back cover without one took the new front's place."""
    taken = {i.desc or "" for i in others}
    each = itertools.chain(("", "Front cover"), (f"Front cover {n}" for n in itertools.count(2)))
    return next(said for said in each if said not in taken)


def _embedded(plan: list[dict[str, Any]]) -> bytes | None:
    """The cover every file carries, to save in the folder, if every file has one."""
    found = None
    for images in _side_by_side(lambda p: MediaFile(str(p["source"])).images or [], plan):
        if not images:
            return None
        if found is None:
            front = [i for i in images if i.type == ImageType.front]
            found = (front or images)[0].data
    return found


def _audio(folder: Path) -> list[dict[str, Any]]:
    files = [
        folder / name
        for name in sorted(os.listdir(folder))
        if not left_out(name)
        and Path(name).suffix.lower() in matching.AUDIO
        and (folder / name).is_file()
        and not (folder / name).is_symlink()
    ]
    return _side_by_side(read_file, files)


# The list in the quarantine folder of what is wrong with each file, for looking at them
# without the curator.
LIST = "What is wrong with these files.txt"


def _listed(params: Mapping[str, Any], folder: str, names: list[str]) -> None:
    whys = (params.get("whys") or {}).get(folder) or {}
    today = datetime.now(UTC).astimezone().strftime("%Y-%m-%d")
    lines = [f"{today}  {folder}/{n}: {whys.get(n) or 'It can’t be read.'}\n" for n in names]
    with (Path(params["quarantine"]) / LIST).open("a", encoding="utf-8") as f:
        f.writelines(lines)


def _list_follows(
    records: Sequence[Mapping[str, Any]], results: Sequence[Mapping[str, Any]]
) -> None:
    """The list in the quarantine folder of what is wrong with each file loses the lines of the
    files that were put back out of it, and goes with the last of them."""
    undone = {r["id"] for r in results if r["outcome"] == "undone"}
    for record in records:
        after = Path(record["path_after"] or "x")
        if record["id"] not in undone or record["action"] not in ("move", "copy"):
            continue
        for folder in after.parents[:6]:
            if (path := folder / LIST).is_file() and not after.exists():
                _without_lines(path, f"/{after.name}: ")
                break


def _without_lines(path: Path, marked: str) -> None:
    try:
        lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
        kept = [line for line in lines if marked not in line]
        if kept == lines:
            return
        if kept:
            path.write_text("".join(kept), encoding="utf-8")
        else:
            path.unlink()
    except OSError as error:
        log.info("The list of what is wrong stays as it is: %s", error.strerror)


def quarantine(
    subject: str, params: Mapping[str, Any], slots: SlotClient, around: Around
) -> dict[str, Any]:
    """Files that can't be read, put together in one folder where they can be looked at
    (decision 0105), each with its undo record first: moved there, or copied out of a folder
    the curator never changes. The rest of the album stays where it is."""
    here, base = Path(params["root"]) / subject, Path(params["quarantine"])
    names, copy = list(params["names"][subject]), bool(params.get("copy"))
    album = Album(subject, params, slots, around)
    try:
        around.take()
        album.folder(base / subject)
        if copy:
            album.coming([(here / name, base / subject / name) for name in names], True)
        for name in names:
            source, dest = here / name, base / subject / name
            if not source.is_file():
                raise Refused(f"{name} is gone since the list was read.", "gone")
            if os.path.lexists(dest):
                raise Refused(f"{name} is in {dest.parent} already.", "there")
            if copy:
                # As it is, whatever is wrong with it: nothing in it is checked but the copy.
                digest = copying.patiently(partial(writing.copy_as_it_is, source, dest))
                album.copied(dest, {"sha_after": digest, "of": str(source)})
            else:
                record = album.keep("move", source, dest, {})
                _rename(album, record, source, dest)
        _listed(params, subject, names)
    except Exception as error:
        _names(error, here / (names[0] if len(names) == 1 else subject))
        return _failed(album, error)
    return {
        "state": "applied",
        "from": subject,
        "to": subject,
        "moved": len(names),
        **({} if copy else dict(zip(("files", "names"), _again_after(here), strict=True))),
    }


# How many turns there are for writing into new folders: each folder has one of them.
TURNS = 64


# What stands in brackets at the end of a folder's name, once or several times.
_IN_BRACKETS = re.compile(r"(?:\s*\([^()/]*\))+$")


def elsewhere_of(params: Mapping[str, Any]) -> list[str]:
    """The folders of the library that may hold the album's release already."""
    return [*(params.get("elsewhere") or ()), *(params.get("like") or ())]


@contextlib.contextmanager
def _its_turn(
    slots: SlotClient,
    changes: Iterable[Mapping[str, Any]],
    subject: str = "",
    away: bool = False,
    elsewhere: Iterable[str] = (),
) -> Iterator[None]:
    """Albums for one new folder are looked at and written one after the other, or each would
    find it free: whichever is second sees the first. An album that goes beside another gets
    its name with a few words in brackets (beside.name), which another may be asked for under:
    those are one turn. Other albums, also of the same artist, go on together. away: the album
    goes into another folder with no new names, as a copy does, which is the subject's folder.
    elsewhere: the folders that have its release already, which it may go into (_joins)."""

    folders = {_turn_of(str(c["path"]["to"]).rpartition("/")[0]) for c in changes if c.get("path")}
    if away and subject:
        folders.add(_turn_of(subject))
    folders |= {_turn_of(str(f)) for f in elsewhere}
    with _turns(slots, folders):
        yield


def _turn_of(folder: str) -> str:
    """The name a folder has its turn by: without what tells it from others of that name."""
    return _IN_BRACKETS.sub("", folder) or folder


@contextlib.contextmanager
def _back_in_turn(subject: str, params: Mapping[str, Any], slots: SlotClient) -> Iterator[None]:
    """An album goes back into a folder that another may be on its way into: the two take turns
    as well; and no last album of an artist's takes along what is back there already (Around)."""
    known = params.get("roots") or ()
    roots = [params.get("home_root"), params.get("root"), *(root for root, _ in known)]
    folders = {subject, str(params.get("home") or subject)}
    for record in (r for r in params["records"] if undoing.goes_back(r)):
        folder = os.path.dirname(record["path_before"])
        inside = [folder[len(root) + 1 :] for root in roots if root and _within(folder, root)]
        folders |= set(inside[:1])
    # Nor is another on its way into a folder that copies, and what a stop left of some beside
    # them, are deleted from.
    copies = [r["path_after"] for r in undoing.copies(params["records"])]
    folders |= {_turn_of(f) for f in _places(copies, roots)}
    moved = _paths_of([*params["records"], *(params.get("later") or ())])
    around = Around(slots, folders | _places(moved, roots))
    with _turns(slots, folders), contextlib.ExitStack() as held:
        held.callback(around.let_go)
        around.take()
        yield


def _within(folder: str, root: str) -> bool:
    return folder == root or folder.startswith(f"{root.rstrip('/')}/")


def _number(folder: str, of: int) -> int:
    return int(hashlib.sha256(folder.casefold().encode()).hexdigest(), 16) % of


@contextlib.contextmanager
def _turns(slots: SlotClient, folders: Iterable[str]) -> Iterator[None]:
    turns = sorted({_number(folder, TURNS) for folder in folders})
    with contextlib.ExitStack() as held:
        for turn in turns:
            held.enter_context(_alone(slots, f"folder-{turn}"))
        yield


# How many locks there are for the folders around the albums: each folder has one of them.
AROUND = 1024


class Around:
    """The folders an album leaves and those it goes to, with all they are in. It holds them
    shared with others from before its first file goes until all that goes with it is in place;
    the last album of an artist's folder has that one alone, to look whether it is the last and
    take along what is left. It took the booklets of another, whose tracks had left already, to
    where nothing shows them, and that album failed (review of release candidate 31).

    None may wait for a folder alone while it holds any shared: two such would wait for each
    other for ever. So it lets go of all of its own first. Who holds one shared has its turns
    already (_turns) and waits for no one who waits here; who has one alone waits only for
    "artists", which is held by none that waits for any of these."""

    def __init__(self, slots: SlotClient, folders: Iterable[str] = ()) -> None:
        self.slots = slots
        within = {p for f in folders for p in (PurePosixPath(f), *PurePosixPath(f).parents)}
        self.turns = sorted({self._turn(str(p)) for p in within if str(p) != "."})
        self._held: contextlib.ExitStack | None = None

    @staticmethod
    def _turn(folder: str) -> int:
        return _number(unicodedata.normalize("NFC", folder), AROUND)

    def take(self) -> None:
        """Holds them, shared; or goes on doing so."""
        if self._held is None:
            self._held = contextlib.ExitStack()
            for turn in self.turns:
                self._held.enter_context(_alone(self.slots, f"around-{turn}", shared=True))

    def let_go(self) -> None:
        held, self._held = self._held, None
        if held is not None:
            held.close()

    @contextlib.contextmanager
    def alone(self, folder: str) -> Iterator[None]:
        """The artist's folder alone, "" for none; then what one album does at a time there."""
        self.let_go()
        with contextlib.ExitStack() as held:
            if folder:
                held.enter_context(_alone(self.slots, f"around-{self._turn(folder)}"))
            held.enter_context(_alone(self.slots, "artists"))
            yield


def _goes_between(subject: str, params: Mapping[str, Any]) -> set[str]:
    """The folders an apply takes files from and to, by their places in their libraries; none
    where it only writes into them."""
    changes = params.get("changes") or ()
    paths = [str(c["path"][end]) for c in changes if c.get("path") for end in ("from", "to")]
    base = params.get("quarantine")
    begun = params.get("begun") or ()
    if not (paths or base or begun or params.get("mode") in ("copy", "move")):
        return set()
    roots = [str(params[of]) for of in ("root", "target") if params.get(of)]
    others = [f"{base}/{subject}/-"] if base else []
    return {
        subject,
        *(path.rpartition("/")[0] for path in paths),
        *(str(c["folder"]) for c in changes if "folder" in c),
        *_places([*others, *_paths_of(begun)], roots),
    }


def _paths_of(records: Iterable[Mapping[str, Any]]) -> list[str]:
    """The paths that records are of."""
    return [str(r[end]) for r in records for end in ("path_before", "path_after") if r[end]]


def _places(paths: Iterable[str], roots: Iterable[str | None]) -> set[str]:
    """The folders these files are in, by their places in each library that has them."""
    folders = {os.path.dirname(path) for path in paths}
    known = [root.rstrip("/") for root in roots if root]
    return {f[len(root) + 1 :] for f in folders for root in known if _within(f, root)}


def apply_album(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """An apply unit: write one album's chosen changes, in place or as a clean copy."""
    around = Around(slots, _goes_between(subject, params))
    away = params.get("mode") in ("copy", "move") and not any(
        c.get("path") for c in params.get("changes") or ()
    )
    with (
        _its_turn(slots, params.get("changes") or (), subject, away, elsewhere_of(params)),
        contextlib.ExitStack() as held,
    ):
        held.callback(around.let_go)
        return _applied(subject, params, slots, around)


def _applied(
    subject: str, params: Mapping[str, Any], slots: SlotClient, around: Around
) -> dict[str, Any]:
    if params.get("gone"):
        return {"state": "refused", "reason": "The album no longer waits to be written."}
    if params.get("none_fits"):
        return _refused(
            Refused(
                "None of its files looks like a track of that release, so nothing was written. "
                "Choose another release for it.",
                "other",
            )
        )
    if params.get("written_on"):
        return _refused(
            Refused(
                "Another job wrote to it after this one was stopped half way through it, so it "
                "stays as it is. In its Changes, undo that one first and then this one.",
                "busy",
            )
        )
    if params.get("begun") or params.get("making"):
        around.take()
        try:
            _taken_back(params.get("begun") or [], params.get("images") or {}, slots, params)
        except Refused as error:
            return _refused(error)
    if params.get("quarantine"):
        return quarantine(subject, params, slots, around)
    if (home := params.get("home")) and (gone := away(home, bool(params.get("had")))):
        return _refused(Refused(f"It stays where it is: {says(gone)}", "disk"))
    if params.get("loose"):
        return _apply_loose(subject, params, slots, around)
    root, target = Path(params["root"]), Path(params["target"])
    copy = params["mode"] == "copy"
    move = params["mode"] == "move"
    here = root / subject
    edited = bool(params.get("by_hand"))
    parts = params.get("parts") or []
    # Use writes tags only (decision 0079): each file stays where it is, its album's tracks
    # in other folders too.
    tags_only = bool(params.get("tags_only"))
    try:
        several = bool(parts) or tags_only
        apart = copy or move or bool(params.get("place"))
        aside = bool(params.get("beside"))
        changes = params["changes"]
        plan = _plan(
            root,
            target,
            subject,
            changes,
            copy,
            edited,
            move,
            several,
            apart,
            aside,
            parts,
            bool(params.get("moves_only")),
            params.get("elsewhere") or (),
            params.get("like") or (),
        )
        _check(plan, copy, edited)
        # What goes with them is looked at only where the tracks leave their folder.
        leaves = not tags_only and any(p["dest"].parent != p["source"].parent for p in plan)
        goes = Along(here, root, params) if leaves else None
        if goes is not None:
            goes.all_legible()
        if parts:
            for part in parts:
                mine = {p["dest"].parent for p in plan if p["key"] in set(part["files"])}
                if len(mine) > 1:
                    raise Refused("The naming template puts the album’s files in several folders.")
    except Refused as error:
        return _refused(error)
    if tags_only:
        return _apply_tags(subject, params, slots, plan)
    if parts:
        return _apply_parts(subject, params, slots, plan, parts, goes, around)
    if params.get("covers"):
        return _apply_covers(subject, params, slots, plan)
    cover, note = (None, "")
    if params.get("cover_path"):
        # A cover chosen by hand (Phase 12): used as it is, whatever its size.
        try:
            cover = Path(params["cover_path"]).read_bytes()
        except OSError:
            cover = None
        if cover is None or dimensions(cover) is None:
            return {
                "state": "refused",
                "reason": "The cover chosen for it can’t be read any more. Choose it again.",
            }
    elif params.get("cover"):
        cover, note = fetch_cover(params["release"], slots, params["user_agent"], params["cover"])
    # Putting folders together only moves files: no cover is saved over the folder's own.
    # With a cover file there already, none is made of the one the tracks carry.
    held = str(params.get("cover_file") or "")
    has_cover = goes.takes(held) if goes is not None else bool(held)
    # Nor does a refresh make one of what they had already.
    alone = params.get("moves_only") or params.get("no_cover")
    keep_cover = None if cover or has_cover or alone else _embedded(plan)
    album = Album(subject, params, slots, around)
    # Nothing renamed, in place (decision 0079: an edit written at once): the album stays in
    # its folder, its disc folders and its tracks in other folders where they are.
    stays = not (copy or move) and all(p["dest"] == p["source"] for p in plan)
    went: Counter[str] = Counter()
    rest: dict[str, Any] = {}
    # Where each folder's tracks go. An album of disc folders that keep their names is in the
    # folder that holds them, not in the first of them.
    to_of = {} if stays else {p["source"].parent: p["dest"].parent for p in plan}
    discs = sorted(set(to_of.values())) if params.get("pieces") else []
    new = here if stays or not plan else plan[0]["dest"].parent
    if len(discs) > 1:
        new = Path(os.path.commonpath(discs))
    # An album of disc folders (decision 0076): each one's covers and booklets go too,
    # before the album's folder, which would otherwise carry them as subfolders.
    pieces = [here / piece for piece in params.get("pieces") or []]

    def besides(copier: copying.Copier | None) -> None:
        if goes is None:
            return
        planned = {p["source"] for p in plan} | album.sidecars
        if new != here:
            went.update(_extras(album, here, new, copier, planned, goes, set(pieces)))
        # Also where the album's folder keeps its name, and only its discs are put together.
        to = {piece: to_of.get(piece, new) if len(discs) > 1 else new for piece in pieces}
        went.update(_of_the_discs(album, root, params, to, copier, planned, goes))
        if new == here:
            return
        if copier is not None and params.get("of_the_artist"):
            went["artist"] = _of_the_artist(album, here, target, new, copier, params, rest)

    # A cover file in the folder the tracks go into, that another album left, stays as it is: none
    # is saved over it, whatever the album has.
    foreign = new != here and new.is_dir() and _has_cover(new)
    try:
        around.take()
        counts = _written(album, plan, cover, bool(params.get("id3v23")), copy, besides)
        went["lyrics"] += counts.pop("lyrics", 0)
        # The one its tracks carry doesn't take the place of one that is there, as where a disc
        # joins its album.
        joins = keep_cover is not None and album.root is not None and _has_cover(new)
        saved = None if foreign else cover or (None if joins else keep_cover)
        name = None
        if saved:
            name = _cover_file(album, new / cover_name(saved), saved)
        if not copy:
            for piece in pieces:
                _tidy(album, piece, root)
            if new != here:
                went["artist"] = _left(album, root, target, here, new, params, rest)
        corrected = _lists_renamed(album, plan, here, pieces, root)
    except Exception as error:
        return _failed(album, error)
    out: dict[str, Any] = {
        "state": "applied",
        "from": subject,
        **({"pieces": list(params["pieces"])} if params.get("pieces") and not stays else {}),
        "to": new.relative_to(target).as_posix() if new != target else "",
        "cover": name,
        "cover_note": note,
        **counts,
        "moved": went.total(),
        **_owners(album),
        # What went with the tracks, by kind; the cover saved came from the tracks' own.
        "with": {k: n for k, n in went.items() if n},
        **({"cover_of": "tracks"} if name and not cover else {}),
        **corrected,
        **({"took": {k: round(n, 2) for k, n in album.took.items()}} if album.took else {}),
    }
    if not copy:
        out["files"], out["names"] = _now(new, plan, out)
        out["given"] = [p["dest"].name for p in plan if p["dest"].parent == new]
    elif params.get("lands"):
        files, names = _now(new, plan, out)
        out["copied"] = {"files": files, "names": names}
        out["behind"] = _behind(here, params.get("pieces") or [], {p["source"] for p in plan})
    root_path = Path(params["root"])
    if stays:
        # Each other folder written in, read again: disc folders, another album's folder.
        others = sorted({p["dest"].parent for p in plan} - {new})
        out["read"] = [
            {"folder": _folder_of(root_path, f), "files": _now(f, plan, out)[0]} for f in others
        ]
    elif not copy:
        # The other albums' folders its tracks came from (decision 0078), read again.
        came = sorted({p["source"].parent for p in plan} - {here, new, *pieces})
        if came:
            out["read"] = [
                {"folder": _folder_of(root_path, f), "files": _now(f, plan, out)[0]}
                for f in came
                if f.is_dir()
            ]
    if move:
        out["mode"] = "move"
    if len(discs) > 1:
        out["discs"] = [
            {
                "folder": disc.relative_to(target).as_posix(),
                "files": _audio(disc),
                "names": sorted(os.listdir(disc)),
            }
            for disc in discs
        ]
    if not copy and new != here:
        out["stayed"] = _behind(here, params.get("pieces") or [], set())
    if goes is not None and (new != here or pieces):
        _told_rest(rest, subject, goes, album, new == here)
        out |= {"rest": rest} if rest else {}
    return out


def _owners(album: Album) -> dict[str, int]:
    return {"owners": album.owners} if album.owners else {}


def _again_after(folder: Path) -> tuple[list[dict[str, Any]], list[str]]:
    return copying.patiently(lambda: (_audio(folder), sorted(os.listdir(folder))))


def _now(
    folder: Path, plan: Sequence[Mapping[str, Any]], out: dict[str, Any]
) -> tuple[list[dict[str, Any]], list[str]]:
    """A folder read again once it is written: its music, and all its names. A disk that fails
    for a moment is asked again. Where it goes on failing, the album is written all the same:
    its files are known by their names until the check that follows the job reads them, and out
    says so ("unread")."""
    try:
        return _again_after(folder)
    except OSError as error:
        log.info("Not read again once it was written: %s", error.strerror)
        out["unread"] = True
        names = sorted(p["dest"].name for p in plan if p["dest"].parent == folder)
        return [{"name": name, "size": 0, "mtime_ns": 0} for name in names], names


def _behind(here: Path, pieces: Sequence[str], went: set[Path]) -> list[str]:
    """The music files of an album's folder that didn't go with a copy of it: those that
    can't be read, and those on no track of its release (0072), named from its folder. None
    where the disk fails: the copy is made all the same."""

    def listed() -> list[str]:
        return [
            f"{piece}/{name}" if piece else name
            for piece in ("", *pieces)
            for name in (sorted(os.listdir(here / piece)) if (here / piece).is_dir() else ())
            if Path(name).suffix.lower() in matching.AUDIO
            and not left_out(name)
            and here / piece / name not in went
        ]

    try:
        return copying.patiently(listed)
    except OSError as error:
        log.info("Not listed again once it was copied: %s", error.strerror)
        return []


# What the disk said, in words.
_DISK = {
    errno.ENOSPC: "there is no room left on the disk",
    errno.EDQUOT: "there is no room left on the disk",
    errno.EROFS: "the folder is read-only",
    errno.EACCES: "the curator may not write there",
    errno.EPERM: "the curator may not write there",
}


def why_not(error: Exception) -> str:
    """Why an album wasn't written, in words the user can use: which file, and what of it."""
    name = getattr(error, "curator_file", None)
    if isinstance(error, matching.Failed):
        return str(error)
    if isinstance(error, writing.Unsupported):
        why = f"its tags can’t be written safely: {error}"
    elif isinstance(error, writing.AudioChanged):
        why = "writing its tags would have changed its audio"
    elif isinstance(error, writing.NotKept):
        why = "it doesn’t keep the tags written to it"
    elif isinstance(error, writing.NotTheSame):
        why = "another program changed it at the same moment, so it was left as it is"
    elif isinstance(error, copying.NotWhole):
        why = "what was read back from the disk isn’t what was copied"
    elif isinstance(error, FileExistsError):
        why = "a file of that name is there already"
    elif isinstance(error, writing.NotRemoved):
        said = _DISK.get(error.errno or 0) or f"the disk gave an error ({error.strerror})"
        allowed = error.errno in (errno.EACCES, errno.EPERM)
        why = (
            "the curator may not remove it from its old folder, so the album stays there"
            if allowed
            else f"it can’t be removed from its old folder, so the album stays there: {said}"
        )
    elif isinstance(error, UnreadableFileError):
        why = "it can’t be read as music"
    elif isinstance(error, Refused):
        return str(error).rstrip(".")
    elif isinstance(error, OSError) and error.errno is not None:
        why = _DISK.get(error.errno) or f"the disk gave an error ({error.strerror})"
    else:
        why = f"{type(error).__name__}: {error}"
    return f"{name}: {why}" if name else f"{why[0].upper()}{why[1:]}"


def _refused(error: Refused) -> dict[str, Any]:
    at = {"at": error.at} if error.at else {}
    return {"state": "refused", "reason": str(error), "code": error.code, **at}


def _code(error: Exception) -> str:
    """Why an album wasn't written, as a word (jobs.WHY)."""
    if isinstance(error, Refused):
        return error.code
    if isinstance(error, matching.Failed):
        return "service"
    if isinstance(error, writing.NotTheSame):
        return "changed"
    if isinstance(error, FileExistsError):
        return "there"
    if isinstance(error, OSError) and not isinstance(error, UnreadableFileError):
        if error.errno in (errno.ENOSPC, errno.EDQUOT):
            return "room"
        return "readonly" if error.errno == errno.EROFS else "disk"
    return "file"


def _failed(album: Album, error: Exception) -> dict[str, Any]:
    """What an apply that failed part way wrote, put back, and why it failed."""
    if not isinstance(error, (matching.Failed, writing.Unsupported, OSError, Refused)):
        # What the words leave out, for the log.
        log.info("Not written: %s: %s", type(error).__name__, error)
    album.around.take()
    results = undo_records(
        list(reversed(album.done)),
        album.images,
        _starting(album.slots),
        album.roots,
        across=_across(album.slots),
    )
    # At once: a job that pauses by it doesn't keep what this unit came to, and put the album
    # back once more as it was resumed, with what another job had written meanwhile.
    with contextlib.suppress(Exception):  # told again with the result, where that is kept
        album.slots.call("undo.marked", results)
    left = {r["outcome"] for r in results} - {"undone"}
    # Only where a file was left: a folder that stays is no file, and one that isn't there any
    # more is put back all the same.
    files = {r["outcome"] for r in results if not r.get("folder")} - {"undone"}
    put_back = "Some files couldn’t be put back." if files else "What was written was put back."
    if AGAIN in files:
        put_back += " Undo, in the album’s Changes, tries that again."
    return {
        "state": "failed",
        "reason": f"{why_not(error)}. {put_back}",
        "code": _code(error),
        "results": results,
        **({"part": True} if left else {}),
    }


def _folder_of(root: Path, folder: Path) -> str:
    """A folder as the index names it: its path under the library's folder."""
    name = folder.relative_to(root).as_posix()
    return "" if name == "." else name


def _apply_tags(
    subject: str, params: Mapping[str, Any], slots: SlotClient, plan: list[dict[str, Any]]
) -> dict[str, Any]:
    """Use (decision 0079): the release's tags written into each file where it is. Names,
    folders and covers are Library's actions. Each folder written in is read again: an album
    of disc folders, and an album's tracks in another album's folder (0076, 0078)."""
    album = Album(subject, params, slots)
    try:
        counts = _write(album, plan, None, bool(params.get("id3v23")))
    except Exception as error:
        return _failed(album, error)
    root = Path(params["root"])
    folders = sorted({p["dest"].parent for p in plan})
    out: dict[str, Any] = {
        "state": "applied",
        "from": subject,
        "to": subject,
        "cover": None,
        "cover_note": "",
        "tags_only": True,
        **counts,
        **_owners(album),
    }
    out["read"] = [{"folder": _folder_of(root, f), "files": _now(f, plan, out)[0]} for f in folders]
    return out


def _apply_parts(
    subject: str,
    params: Mapping[str, Any],
    slots: SlotClient,
    plan: list[dict[str, Any]],
    parts: list[dict[str, Any]],
    goes: Along | None,
    around: Around,
) -> dict[str, Any]:
    """A folder holding two albums (decision 0077), or one twice: each written into its own
    folder, with its own cover; the folder's other files go with the first, and audio files
    that fit neither stay (0072). Whole or not at all, as one album."""
    root, target = Path(params["root"]), Path(params["target"])
    copy = params["mode"] == "copy"
    lands = bool(params.get("lands"))
    here = root / subject
    album = Album(subject, params, slots, around)
    counts = {"written": 0, "renamed": 0, "moved": 0}
    made: list[dict[str, Any]] = []
    rest: dict[str, Any] = {}
    once = len({part["release"] for part in parts}) == 1  # one album, twice
    pieces = [here / piece for piece in params.get("pieces") or []]
    try:
        around.take()
        for part in parts:
            files = set(part["files"])
            mine = [p for p in plan if p["key"] in files]
            if not mine:
                continue
            cover, note = (None, "")
            if part.get("cover"):
                cover, note = fetch_cover(
                    part["release"], slots, params["user_agent"], part["cover"]
                )
            new = mine[0]["dest"].parent
            # The folder's own cover stays the first one's, where that is known to be its.
            held = str(params.get("cover_file") or "")
            its = not made and (new == here or once) and (goes is None or goes.takes(held))
            keep_cover = None if cover or (held and its) else _embedded(mine)
            done = _written(album, mine, cover, bool(params.get("id3v23")), copy)
            counts["written"] += done["written"]
            counts["renamed"] += done["renamed"]
            saved = cover or keep_cover
            name = _cover_file(album, new / cover_name(saved), saved) if saved else None
            made.append({"new": new, "cover": name, "note": note})
        first = made[0]["new"] if made else here
        if goes is not None:
            planned = {p["source"] for p in plan} | album.sidecars
            to = dict.fromkeys(pieces, first)
            others = _others(album, here, first, copy, planned, goes, root, params, to)
            for piece in pieces if not copy else ():
                _tidy(album, piece, root)
            if not copy and here not in [m["new"] for m in made]:
                others["artist"] = _left(album, root, target, here, first, params, rest)
            counts["moved"] = others.total()
        if not copy:
            _tidy(album, here, root)
        corrected = _lists_renamed(album, plan, here, pieces, root)
    except Exception as error:
        return _failed(album, error)

    def where(folder: Path) -> str:
        return folder.relative_to(target).as_posix() if folder != target else ""

    out: dict[str, Any] = {
        "state": "applied",
        "from": subject,
        "to": where(made[0]["new"]) if made else subject,
        "cover": made[0]["cover"] if made else None,
        "cover_note": made[0]["note"] if made else "",
        **counts,
        **_owners(album),
    }

    def read_again(folder: Path) -> dict[str, Any]:
        return dict(zip(("files", "names"), _now(folder, plan, out), strict=True))

    # The other albums' folders, for the index (decision 0077).
    out["also_to"] = [
        {"to": where(m["new"]), **({} if copy and not lands else read_again(m["new"]))}
        for m in made[1:]
    ]
    if made and (not copy or lands):
        read = read_again(made[0]["new"])
        out.update({"copied": read} if copy else read)
        out["given"] = [p["dest"].name for p in plan if p["dest"].parent == made[0]["new"]]
    if made and copy and lands:
        went = {p["source"] for p in plan}
        out["behind"] = _behind(root / subject, params.get("pieces") or [], went)
    if params["mode"] == "move":
        out["mode"] = "move"
    out |= corrected
    if here not in [m["new"] for m in made]:
        if not copy:
            out["stayed"] = _behind(here, params.get("pieces") or [], set())
        if goes is not None:
            _told_rest(rest, subject, goes, album)
        out |= {"rest": rest} if rest else {}
    return out


def _apply_covers(
    subject: str, params: Mapping[str, Any], slots: SlotClient, plan: list[dict[str, Any]]
) -> dict[str, Any]:
    """Covers for a folder with several albums, before Rename has taken them apart: each one's
    own, in its files. A cover file in the folder would be all of theirs: each gets one with a
    folder of its own. One that none was found for stays without."""
    album = Album(subject, params, slots)
    counts, notes, found = Counter[str](), [], 0
    try:
        for part in params["covers"]:
            mine = [p for p in plan if p["key"] in set(part["files"])]
            cover, note = fetch_cover(
                part["cover"].get("release"), slots, params["user_agent"], part["cover"]
            )
            notes += [note] if note else []
            if cover is not None and mine:
                counts.update(_write(album, mine, cover, bool(params.get("id3v23"))))
                found += 1
        albums = max([len(params["covers"]), *(int(p.get("of") or 0) for p in params["covers"])])
        if found and found < albums:
            notes.append(f"Covers were written for {found} of the {albums} albums in it.")
    except Exception as error:
        return _failed(album, error)
    out: dict[str, Any] = {
        "state": "applied",
        "from": subject,
        "to": subject,
        "cover": None,
        "cover_note": " ".join(dict.fromkeys(notes)),
        "covered": found,
        "written": counts["written"],
        "renamed": 0,
        "moved": 0,
        **_owners(album),
    }
    root = Path(params["root"])
    here = root / subject
    out["files"], out["names"] = _now(here, plan, out)
    others = sorted({p["dest"].parent for p in plan} - {here})
    out["read"] = [{"folder": _folder_of(root, f), "files": _now(f, plan, out)[0]} for f in others]
    return out


def _missing(
    root: Path,
    here: Path,
    changes: Sequence[Mapping[str, Any]],
    parts: Sequence[Mapping[str, Any]],
    copy: bool,
) -> set[str]:
    """The files of a folder of loose tracks that aren't there any more, where they belong to a
    group: the rest of the folder goes on without that group."""
    grouped = {f for part in parts for f in part["files"]}
    out = set()
    for change in changes:
        source = (root / change["folder"] if "folder" in change else here) / change["file"]
        linked = source.is_symlink() and not copy
        if change["file"] in grouped and not linked and not source.is_file():
            out.add(change["file"])
    return out


def _apply_loose(
    subject: str, params: Mapping[str, Any], slots: SlotClient, around: Around
) -> dict[str, Any]:
    """A folder of loose tracks (decision 0097): the albums nearly whole among them into
    their folders, and the single tracks where the way chosen puts them, whole or not at all.
    A track whose name is taken where it would go stays, with its tags as they are: one of
    hundreds doesn't hold the rest up."""
    root, target = Path(params["root"]), Path(params["target"])
    copy, move = params["mode"] == "copy", params["mode"] == "move"
    here = root / subject
    taken: list[str] = []
    changes = []
    had: list[str] = []
    present = _Present(here, root)
    kind_of = {f: part["kind"] for part in params["loose"]["parts"] for f in part["files"]}
    # A file that is gone since the folder was identified stops its own group and no other.
    missing = _missing(root, here, params["changes"], params["loose"]["parts"], copy)
    stopped = {
        f for part in params["loose"]["parts"] if missing & {*part["files"]} for f in part["files"]
    }
    asked, held = _each_album_a_folder(
        root,
        target,
        subject,
        [c for c in params["changes"] if c["file"] not in stopped],
        params["loose"]["parts"],
    )
    for change in asked:
        # Compared without the case, as a share may (Windows, macOS).
        to = target / change["path"]["to"] if change["path"] else target / subject / change["file"]
        if change.get("home") and (here / change["file"]).is_file():
            # A track an album in Library misses: tagged as the album's other tracks are.
            theirs = _as_album(here / change["file"], to.parent, change)
            if theirs is None:
                taken.append(change["file"])
                continue
            change = theirs
        if to != here / change["file"] and _is_taken(to):
            taken.append(change["file"])
        elif to != here / change["file"] and present.has(to, change, kind_of.get(change["file"])):
            taken.append(change["file"])
            had.append(change["file"])
        else:
            changes.append(change)
            present.goes(to, change, kind_of.get(change["file"]))
    if missing and not changes and not taken:
        # Every group is stopped: nothing else is to go.
        return _refused(Refused(gone_from_it(sorted(missing)), "gone"))
    try:
        plan = _plan(root, target, subject, changes, copy, move=move, several=True)
        _check(plan, copy)
    except Refused as error:
        return _refused(error)
    album = Album(subject, params, slots, around)
    counts = {"written": 0, "renamed": 0, "moved": 0}
    made: list[tuple[dict[str, Any], Path]] = []
    came = {p["source"].parent for p in plan} if plan and not copy else {here}
    try:
        around.take()
        for part in params["loose"]["parts"]:
            files = set(part["files"])
            mine = [p for p in plan if p["key"] in files]
            if not mine:
                continue
            # The cover an album's files all carry, read while they are where they were.
            cover = _embedded(mine) if part["kind"] in ("album", "single") else None
            done = _written(album, mine, None, bool(params.get("id3v23")), copy)
            counts["written"] += done["written"]
            counts["renamed"] += done["renamed"]
            new = mine[0]["dest"].parent
            if part["kind"] in ("together", "along"):
                # As they lay: in the folder, or in its disc folders.
                made += [(part, f) for f in sorted({p["dest"].parent for p in mine})]
                if part["kind"] == "together" and (copy or move):
                    # The collection's folder goes into the library, with what else it holds.
                    planned = {p["source"] for p in plan} | album.sidecars
                    goes = Along(here, root, params, own=True)
                    counts["moved"] = _others(
                        album, here, target / subject, copy, planned, goes
                    ).total()
                continue
            if cover and not _has_cover(new):
                _cover_file(album, new / cover_name(cover), cover)
            made.append((part, new))
        if not copy:
            _tidy(album, here, root)
    except Exception as error:
        return _failed(album, error)
    out: dict[str, Any] = {
        "state": "applied",
        "from": subject,
        "to": subject,
        "cover": None,
        "cover_note": "",
        **counts,
        **_owners(album),
        "taken": taken,
        "had": had,
        # The files that are gone, whose groups stayed as they were.
        **({"gone": sorted(missing)} if missing else {}),
        # Albums that stay where they are, as their folder is the library's already.
        **({"held": held} if held else {}),
        # Each file that went, and what it is now.
        "went": {p["key"]: p["dest"].relative_to(target).as_posix() for p in plan},
    }
    # Each other folder its tracks went to.
    out["also_to"] = [
        {
            "kind": part["kind"],
            "release": part["release"],
            "to": folder.relative_to(target).as_posix() if folder != target else "",
            **dict(zip(("files", "names"), _now(folder, plan, out), strict=True)),
        }
        for part, folder in made
        if folder not in came
    ]
    if not copy:
        # What is left where they came from: the folder, or its disc folders.
        out["here"] = [
            {
                "folder": _folder_of(root, folder),
                **dict(
                    zip(
                        ("files", "names"),
                        _now(folder, plan, out) if folder.is_dir() else ([], []),
                        strict=True,
                    )
                ),
            }
            for folder in sorted(came)
        ]
    if move:
        out["mode"] = "move"
    return out


def _there(target: Path, top: str) -> Path | None:
    """The folder a name asks for, as the disk has it in whatever capitals, where it is."""
    at = target
    for name in PurePosixPath(top).parts:
        try:
            names = os.listdir(at)
        except OSError:
            return None
        exact = name if name in names else None
        same = writing.alike(name)
        found = exact or next((n for n in sorted(names) if writing.alike(n) == same), None)
        if found is None:
            return None
        at = at / found
    return at


def _each_album_a_folder(
    root: Path,
    target: Path,
    subject: str,
    changes: Sequence[Mapping[str, Any]],
    parts: Sequence[Mapping[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The changes with each album that goes to a folder of one name in a folder of its own: an
    album whose names ask for the folder another album of this go has, or another release the
    library has, goes beside it (beside.name, as decision 0108 has it). The same release joins
    the folder, as what is missing goes in and what is there stays. One that the library has
    under that name without either telling which release it is stays, and is told: held, each
    with its files, why and folder. Never mixed into another album's, as its names would be."""
    out = {c["file"]: {**c} for c in changes}
    given: dict[str, tuple[str, dict[str, str]]] = {}
    here = root / subject
    held: list[dict[str, Any]] = []
    for part in parts:
        mine = [out[f] for f in part["files"] if f in out and out[f]["path"]]
        tops = {str(PurePosixPath(c["path"]["to"]).parent) for c in mine}
        # Single songs that go each into an album of its own are albums here.
        if part["kind"] not in ("album", "single") or len(tops) != 1 or "." in tops:
            continue
        [top] = tops
        named = beside.about(
            (root / mine[0]["folder"] if "folder" in mine[0] else here) / mine[0]["file"],
            mine[0]["tags"],
        )
        key, final = writing.alike(top), top
        used = {target / t for t, _ in given.values()}
        if key in given:
            before = given[key][1]
            if not (named["release"] and named["release"] == before["release"]):
                final = (
                    beside.name(target / top, named, before, used).relative_to(target).as_posix()
                )
        elif (there := _there(target, top)) is not None and here not in (there, *there.parents):
            sources = [(root / c["folder"] if "folder" in c else here) / c["file"] for c in mine]
            theirs = [beside.about(p) for p in beside.others(there, sources)[:5]]
            releases = {t["release"] for t in theirs}
            if theirs and named["release"] not in releases:
                if named["release"] and "" not in releases:
                    new = beside.name(there, named, theirs[0], used)
                    final = new.relative_to(target).as_posix()
                else:
                    held.append(
                        {"files": sorted(c["file"] for c in mine), "why": UNKNOWN, "folder": top}
                    )
                    for c in mine:
                        del out[c["file"]]
                    continue
        if final != top:
            for c in mine:
                c["path"] = {**c["path"], "to": f"{final}/{PurePosixPath(c['path']['to']).name}"}
        given[writing.alike(final)] = (final, named)
    return [out[c["file"]] for c in changes if c["file"] in out], held


# What an album's tracks have in common, which one more track of it takes from them.
_SHARED = (
    "album",
    "albumartist_sort",
    "disctotal",
    "year",
    "month",
    "day",
    "original_year",
    "original_month",
    "original_day",
    "albumtype",
    "albumtypes",
    "comp",
    "label",
    "country",
    "catalognum",
    "barcode",
    "asin",
    "media",
    "script",
    "language",
    "albumstatus",
    "albumdisambig",
    "mb_albumid",
    "mb_releasegroupid",
    "mb_albumartistid",
    "mb_albumartistids",
)


def _as_album(source: Path, folder: Path, change: Mapping[str, Any]) -> dict[str, Any] | None:
    """A loose track's change with the tags of the album it goes to, as the tracks there have
    them now, edits by hand included; None when none of them names that release any more."""
    home = change["home"]
    beside = None
    for name in sorted(os.listdir(folder)) if folder.is_dir() else ():
        if left_out(name) or Path(name).suffix.lower() not in matching.AUDIO:
            continue
        with contextlib.suppress(Exception):  # one that can't be read says nothing
            media = MediaFile(str(folder / name))
            if media.mb_albumid != home["release"]:
                continue
            # One of the same disc says how many tracks that disc has.
            if beside is None or (media.disc or 1) == home["disc"]:
                beside = (folder / name, media)
            if (media.disc or 1) == home["disc"]:
                break
    if beside is None:
        return None
    path, media = beside
    own = MediaFile(str(source))
    values: dict[str, Any] = {f: tagged(media, f) for f in _SHARED}
    same_disc = (media.disc or 1) == home["disc"]
    values.update(
        track=home["track"],
        tracktotal=media.tracktotal if same_disc else None,
        # A disc number only where the album's tracks have one.
        disc=home["disc"] if media.disc else None,
        mb_releasetrackid=None,
    )
    tags = [t for t in change["tags"] if t["field"] not in values and t["field"] != "albumartist"]
    for field, to in values.items():
        now = getattr(own, field, None)
        if not _same(now, to):
            tags.append({"field": field, "from": now, "to": to})
    credited, now_credited = several.read(path), several.read(source)

    def said(values: list[str]) -> Any:
        return values[0] if len(values) == 1 else (values or None)

    now, to = said(now_credited.get("albumartist") or []), said(credited.get("albumartist") or [])
    if not _same(now, to):
        tags.append({"field": "albumartist", "from": now, "to": to})
    return {**change, "tags": tags}


# The parts of a folder of loose tracks that go each into an album: their tracks are told apart
# by disc and number. The others go into a folder that is shared, where two songs of one title
# can be by two artists: there only a file of the same name in another format is the same song.
_TRACKED = ("album", "single", "home")


class _Present:
    """What is in the folders the songs of a press go to, looked at once each: an album of the
    same release that was written there before, in another format, doesn't go in twice."""

    def __init__(self, here: Path, root: Path) -> None:
        self.here, self.root = here, root
        self._tracks: dict[Path, set[tuple[str, str]]] = {}
        self._names: dict[Path, set[str]] = {}

    def _track(self, change: Mapping[str, Any]) -> tuple[str, str]:
        source = (self.root / change["folder"] if "folder" in change else self.here) / change[
            "file"
        ]
        return beside.track_of(beside.about(source, change["tags"]))

    def has(self, to: Path, change: Mapping[str, Any], kind: str | None) -> bool:
        """Whether a file's track is there already, whatever the format and name of its file; in
        a shared folder, whether its name is, in another format."""
        if kind not in _TRACKED:
            if to.parent not in self._names:
                self._names[to.parent] = beside.stems_in(to.parent)
            return writing.alike(to.stem) in self._names[to.parent]
        if to.parent not in self._tracks:
            self._tracks[to.parent] = beside.tracks_in(to.parent)
        return bool(self._tracks[to.parent]) and self._track(change) in self._tracks[to.parent]

    def goes(self, to: Path, change: Mapping[str, Any], kind: str | None) -> None:
        """A file that goes is there for the next of the same press."""
        if kind not in _TRACKED:
            self._names.setdefault(to.parent, set()).add(writing.alike(to.stem))
        else:
            self._tracks.setdefault(to.parent, set()).add(self._track(change))


def _is_taken(path: Path) -> bool:
    if os.path.lexists(path):
        return True
    try:
        names = os.listdir(path.parent)
    except OSError:
        return False
    return writing.alike(path.name) in map(writing.alike, names)


def _has_cover(folder: Path) -> bool:
    return cover_file(os.listdir(folder)) is not None


def _write(
    album: Album, plan: list[dict[str, Any]], cover: bytes | None, v23: bool
) -> dict[str, int]:
    written = renamed = 0
    done = _into_the_files(album, plan, cover, v23)
    for p in plan:
        try:
            with album.written_anew(p["source"], p["dest"]):
                _one(album, p, cover, v23, done.get(p["source"]))
        except Exception as error:
            _names(error, p["source"])
            raise
        written += bool(p["tags"] or p.get("drop") or cover is not None) and not p.get("as_it_is")
        renamed += bool(p["dest"] != p["source"])
    return {"written": written, "renamed": renamed}


# Files of an album written into in one go, at most, and how much there may be before and after
# their music: several times that is in memory meanwhile, a gigabyte for 32 tracks with covers of
# 8 MB (review of release candidate 31).
TOGETHER = 32
IN_MEMORY = 32 << 20


def _batches(todo: Sequence[dict[str, Any]]) -> Iterator[list[dict[str, Any]]]:
    unknown = [p for p in todo if not isinstance(p.get("where"), writing.Layout)]
    for p, where in zip(
        unknown, _side_by_side(lambda p: _layout(p["source"]), unknown), strict=True
    ):
        p["where"] = where if isinstance(where, writing.Layout) else None
    some: list[dict[str, Any]] = []
    held = 0
    for p in todo:
        where = p["where"]
        ends = where.start + p["source"].stat().st_size - where.end if where else 0
        if some and (len(some) == TOGETHER or held + ends > IN_MEMORY):
            yield some
            some, held = [], 0
        some.append(p)
        held += ends
    if some:
        yield some


def _into_the_files(
    album: Album, plan: list[dict[str, Any]], cover: bytes | None, v23: bool
) -> dict[Path, dict[str, Any]]:
    """The tracks whose change fits in the space their old tags took, written into the files
    themselves (0106), side by side: the old tags of all of them kept first, then each file
    written, with the disk waited for once for them all. One after the other, the disk was
    waited for by each (decision 0110). Their records, by file; the others are for _one."""
    done: dict[Path, dict[str, Any]] = {}
    todo = [p for p in plan if p["tags"] or p.get("drop") or cover is not None]

    def look(p: dict[str, Any]) -> in_place.Change | None:
        edit = _edit(p["tags"], cover, v23, p.get("drop"))
        return in_place.worked_out(p["source"], edit, p.get("where"))

    def write(one: tuple[dict[str, Any], in_place.Change]) -> Exception | None:
        try:
            in_place.written(one[0]["source"], one[1])
        except Exception as error:
            _names(error, one[0]["source"])
            return error
        return None

    for some in _batches(todo):
        began = time.monotonic()
        changes = _side_by_side(look, some)
        fits = []
        for p, change in zip(some, changes, strict=True):
            if change is not None and change.nothing:
                # Nothing is written, and nothing noted: an Undo of what was written before
                # took the note for a change by something else.
                p["as_it_is"] = True
            elif change is not None:
                fits.append((p, change))
        album.spent("read", began)
        if not fits:
            continue
        before = len(album.done)
        album.keep_all(fits)
        records = album.done[before:]
        began = time.monotonic()
        errors = _side_by_side(write, fits)
        album.spent("disk", began)
        album.written_all([r for r, error in zip(records, errors, strict=True) if error is None])
        # One that another program changed meanwhile was left: nothing of it is put back.
        left = [isinstance(error, writing.NotTheSame) for error in errors]
        if any(left):
            album.not_made([r for r, is_left in zip(records, left, strict=True) if is_left])
        if failed := next((error for error in errors if error is not None), None):
            raise failed
        done |= {p["source"]: record for (p, _), record in zip(fits, records, strict=True)}
        del changes, fits, records  # before the next are read
    album.took["small"] += len(done)
    return done


def _to_mend(source: Path) -> bool:
    try:
        return mend.of(mutagen.File(str(source))) is not None
    except mutagen.MutagenError, OSError:
        return False


def _nothing(_copy: Path) -> None:
    """No tag changes."""


def _names(error: Exception, source: Path) -> None:
    """Which file an error is about, for the reason the screens give."""
    if not hasattr(error, "curator_file"):
        error.curator_file = source.name  # type: ignore[attr-defined]


def _copy_tracks(
    album: Album,
    copier: copying.Copier,
    plan: list[dict[str, Any]],
    cover: bytes | None,
    v23: bool,
) -> int:
    """The tracks of a clean copy on their way, with the lyrics files beside them; how many
    of those."""
    for folder in dict.fromkeys(p["dest"].parent for p in plan):
        album.folder(folder)
    copier.expects([(p["source"], p["dest"]) for p in plan])
    lyrics = 0
    for p in plan:
        changes = p["tags"] or p.get("drop") or cover is not None
        edit = _edit(p["tags"], cover, v23, p.get("drop")) if changes else None
        if edit is None and _to_mend(p["source"]):
            edit = _nothing  # its copy begins as it should, whatever its tags
        copier.add(p["source"], p["dest"], edit)
        for path, ext in _sidecars_of(p["source"]):
            album.sidecars.add(path)
            new = p["dest"].with_name(p["dest"].stem + ext)
            if new.name not in copier.names(new.parent):
                copier.add(path, new)
                lyrics += 1
    return lyrics


def _written(
    album: Album,
    plan: list[dict[str, Any]],
    cover: bytes | None,
    v23: bool,
    copy: bool,
    then: Callable[[copying.Copier | None], None] | None = None,
) -> dict[str, int]:
    """An album's tracks written, where they are or as copies; then: what goes with them,
    which copies wait for the disk together with (copying.py)."""
    if not copy:
        counts = _write(album, plan, cover, v23)
        for folder in dict.fromkeys(p["dest"].parent for p in plan if p["dest"] != p["source"]):
            _capitals(album, folder)
        _in_other_capitals(album, plan)
        if then is not None:
            then(None)
        return counts
    copier = copying.Copier(album.copied, album.coming)
    try:
        lyrics = _copy_tracks(album, copier, plan, cover, v23)
        if then is not None:
            then(copier)
    finally:
        copier.finish()
    for p in plan:
        _new_lyrics(album, p)
    for on, much in copier.took.items():
        album.took[on] += much
    return {"written": len(plan), "renamed": 0, "lyrics": lyrics}


def _capitals(album: Album, folder: Path) -> None:
    """On a disk that doesn't tell capitals apart, or the two ways an accent is stored, files
    renamed into a folder of the same name written otherwise stay where they are: the folder gets
    the one asked for, and so do the ones it is in, up to the library's own."""
    for each in (*reversed(folder.parents), folder):
        if album.root is None or album.root not in each.parents:
            continue
        forms = (unicodedata.normalize(form, each.name) for form in ("NFC", "NFD"))
        others = {each.name.swapcase(), *forms} - {each.name}
        if others and not any(os.path.lexists(each.with_name(other)) for other in others):
            return  # it tells them apart
        names = os.listdir(each.parent)
        if each.name in names:
            continue
        was = next((n for n in names if writing.alike(n) == writing.alike(each.name)), None)
        if was is not None:
            # Not a file's record: the artist's other albums are in the same folder (trail.py).
            record = album.keep("folder", each.with_name(was), each, {"made": False})
            writing.move(each.with_name(was), each)
            album.written(record, each, {})


def _in_other_capitals(album: Album, plan: Sequence[Mapping[str, Any]]) -> None:
    """What else is in an album's folder that was given other capitals, such as its cover, is
    in the one it was in still, but by another path: records know a file by that (trail.py)."""
    told = {str(r["path_after"]) for r in album.done}
    for old, new in dict.fromkeys((p["source"].parent, p["dest"].parent) for p in plan):
        if old == new or not old.is_dir() or not old.samefile(new):
            continue
        for name in sorted(os.listdir(new)):
            path = new / name
            if str(path) not in told and not path.is_symlink() and not writing.is_temp(name):
                album.written(album.keep("move", old / name, path, {}), path, {})


# A track's lyrics files beside it (Phase 17; Finding 013): "<name>.lrc" or "<name>.txt",
# and Music & Artist Information's "<name>.<ext>.lrc".
SIDECARS = (".lrc", ".txt")


def _sidecars_of(source: Path) -> list[tuple[Path, str]]:
    """A track's lyrics files that exist, each with the ending its new name keeps."""
    found = [(source.with_suffix(ext), ext) for ext in SIDECARS]
    found += [(source.with_name(source.name + ext), source.suffix + ext) for ext in SIDECARS]
    return [(path, ext) for path, ext in found if path.is_file() and not path.is_symlink()]


def _one(
    album: Album,
    p: dict[str, Any],
    cover: bytes | None,
    v23: bool,
    record: dict[str, Any] | None = None,
) -> None:
    """One track written, its lyrics files carried to its new name, and new ones made.
    record: of its tags, written already (_into_the_files)."""
    source, dest = p["source"], p["dest"]
    if record is None:
        _file(p, album, cover, v23)
    elif dest != source:
        _rename(album, record, source, dest)
    if dest != source:
        for path, ext in _sidecars_of(source):
            album.sidecars.add(path)
            new = dest.with_name(dest.stem + ext)
            if os.path.lexists(new):
                continue
            _move_file(album, path, new)
    _new_lyrics(album, p)


def _new_lyrics(album: Album, p: dict[str, Any]) -> None:
    for side in p.get("sidecars") or []:
        path = p["dest"].with_suffix(str(side["ext"]))
        data = None if side["text"] is None else str(side["text"]).encode("utf-8")
        if side.get("over") and path.is_file():
            _other_lyrics(album, path, data)
        elif data is not None:
            _new_file(album, path, data)


def _other_lyrics(album: Album, path: Path, data: bytes | None) -> None:
    """A lyrics file replaced by a refresh, or taken away (None) where one of the other ending
    has its place; what it held is kept for Undo."""
    held = path.read_bytes()
    if path.is_symlink() or held == data:
        return
    old = hashlib.sha256(held).hexdigest()
    if data is None:
        detail = {"replaced": old, "rights": writing.rights(path)}
        record = album.keep("file", path, path, detail, pieces={old: held})
        path.unlink()
        album.written(record, path, {"sha_after": None})
        return
    record = album.keep("file", path, path, {"replaced": old}, pieces={old: held})
    with album.written_anew(path, path):
        writing.write_new(path, data, path, over=True)
    album.written(record, path, {"sha_after": hashlib.sha256(data).hexdigest()})


def _file(p: dict[str, Any], album: Album, cover: bytes | None, v23: bool) -> None:
    source, dest, tags = p["source"], p["dest"], p["tags"]
    if (tags or p.get("drop") or cover is not None) and not p.get("as_it_is"):
        edit = _edit(tags, cover, v23, p.get("drop"))
        # A file written whole reads and writes all of it: one at a time in a library, whatever
        # the actions under way, as they share the disk.
        with _alone(album.slots, f"library-{album.base['library']}"):
            began = time.monotonic()
            before = writing.examine(source)
            head, tail = writing.envelope(source, before.layout)
            images = [i.data for i in MediaFile(str(source)).images or []]
            packed, pieces = writing.pack(head, tail, images, before.layout.ogg)
            detail = {
                "digest": before.digest,
                "sha_before": before.sha256,
                "to": str(dest),
                **writing.odd_pages(source, before.layout, head),
            }
            record = album.keep("tags", source, None, detail, packed, pieces)
            try:
                after = writing.write_copy(source, source, edit, before)
            except writing.NotTheSame:
                album.not_made([record])
                raise
            if after.sha256 == before.sha256:
                p["as_it_is"] = True
                album.not_made([record])  # of nothing: the file is as it was
            else:
                album.written(record, source, {"sha_after": after.sha256})
            album.spent("whole_time", began)
            album.took["whole"] += 1
        if p.get("as_it_is"):
            _file(p, album, cover, v23)
        elif dest != source:
            _rename(album, record, source, dest)
    elif dest != source:
        record = album.keep("move", source, dest, {})
        _rename(album, record, source, dest)


def _new_file(album: Album, path: Path, data: bytes) -> None:
    """A lyrics file made beside its track, never over one already there (0049)."""
    if os.path.lexists(path):
        return
    record = album.keep("file", None, path, {})
    # Fails, rather than replace, if a file of that name appeared.
    writing.write_new(path, data, _first_audio(path.parent))
    album.written(record, path, {"sha_after": hashlib.sha256(data).hexdigest()})


def _rename(album: Album, record: dict[str, Any], source: Path, dest: Path) -> None:
    folders = [f for f in reversed(dest.parents) if not f.exists()]
    made = [album.keep("folder", None, folder, {"made": True}) for folder in folders]
    try:
        writing.move(source, dest, partial(album.goes_across, record))
    except FileExistsError:
        if record["action"] == "move":
            album.not_made([record])  # the file of that name is another's, not to be put back
        raise
    for folder_record, folder in zip(made, folders, strict=True):
        album.written(folder_record, folder, {})
    album.written(record, dest, {})


def _has_audio(folder: Path) -> bool:
    return any(
        Path(name).suffix.lower() in matching.AUDIO and not left_out(name)
        for _, _, names in os.walk(folder)
        for name in names
    )


def numbered(name: str, taken: Container[str]) -> str:
    """The name, or with (2), (3) before its extension when another file has it."""
    stem, ext = os.path.splitext(name)
    n = 1
    while name in taken:
        n += 1
        ending = f" ({n}){ext}"
        name = writing.cut(stem, writing.NAME_MAX - writing.in_bytes(ending)) + ending
    return name


def _alike(one: Path, other: Path) -> bool:
    return (
        one.is_file()
        and other.is_file()
        and one.stat().st_size == other.stat().st_size
        and _sha(one) == _sha(other)
    )


# What goes with an album besides its tracks, as the screens count it (decision 0104).
_SCANS = IMAGES | {".pdf"}


def _kind(name: str, inside: bool = False) -> str:
    """A cover, a booklet or scan, a lyrics file, or another; inside: in a folder of its own
    beside the tracks, as scans are."""
    path = Path(name)
    if path.suffix.lower() in IMAGES and not inside and path.stem.lower() in PLAYED_COVERS:
        return "covers"
    if path.suffix.lower() in _SCANS:
        return "scans"
    return "lyrics" if path.suffix.lower() == ".lrc" else "other"


def _copy_folder(album: Album, copier: copying.Copier, source: Path, dest: Path) -> list[str]:
    """A folder beside the tracks, such as scans, copied with what it holds; its files."""
    album.folder(dest)
    names = []
    inside = sorted(source.iterdir())
    copier.expects([(p, dest / p.name) for p in inside if p.is_file() and not p.is_symlink()])
    for path in inside:
        if path.is_symlink():
            continue
        if path.is_dir():
            names += _copy_folder(album, copier, path, dest / path.name)
        elif path.is_file():
            copier.add(path, dest / path.name)
            names.append(path.name)
    return names


def _move_file(album: Album, source: Path, dest: Path) -> None:
    """A file that goes with the tracks, such as a cover, moved, its record first."""
    record = album.keep("move", source, dest, {})
    try:
        with album.written_anew(source, dest):
            writing.move(source, dest, partial(album.goes_across, record))
    except Exception as error:
        _names(error, source)
        if isinstance(error, (FileExistsError, PermissionError, writing.NotRemoved)):
            album.not_made([record])
        raise
    album.written(record, dest, {})


def _move_folder(album: Album, source: Path, dest: Path) -> None:
    """A folder beside the tracks, such as scans, moved whole; between two mounts, where that
    can't be, file by file, each with a record of its own, as copying does."""
    record = album.keep("move", source, dest, {})
    try:
        writing.move(source, dest)
    except OSError as error:
        if error.errno != errno.EXDEV:
            _names(error, source)
            if isinstance(error, (FileExistsError, PermissionError, writing.NotRemoved)):
                album.not_made([record])
            raise
    else:
        album.written(record, dest, {})
        return
    album.not_made([record])
    _move_inside(album, source, dest)


def _move_inside(album: Album, source: Path, dest: Path) -> None:
    """A folder moved file by file, so that each goes back by itself; an empty one, which none
    would bring back, whole."""
    album.folder(dest)
    for path in sorted(source.iterdir()):
        if path.is_symlink():
            continue
        if path.is_dir():
            inside = _move_inside if any(path.iterdir()) else _move_folder
            inside(album, path, dest / path.name)
        elif path.is_file():
            _move_file(album, path, dest / path.name)
    _tidy(album, source, source.parent)


class Along:
    """What goes with the tracks of an album from the folder they are in (along.py)."""

    def __init__(
        self, here: Path, root: Path, params: Mapping[str, Any], own: bool = False
    ) -> None:
        self.here, self.root = here, root
        self.pieces = set(params.get("pieces") or [])
        named = {str(n.get("album")): n for c in params["changes"] if (n := c.get("names"))}
        # The tracks lie in the artist's folder: files called as the artist's are the artist's.
        in_the_artists = here != root and _artists_old(root, params) == here
        self.artists = in_the_artists or along.is_named_for(here.name, list(named.values()))
        # In a folder with other albums, or that had them until they were renamed, only what
        # names the tracks, and a cover, is known to be theirs.
        self.among = (
            not own
            and here != root
            and here.is_dir()
            and (
                bool(params.get("others_left"))
                or along.is_among_others(here, self.pieces, list(named.values()), self.artists)
            )
        )

    def takes(self, name: str) -> bool:
        """Whether a file beside the tracks, by its name, goes with them."""
        if not name or (self.among and not along.is_a_cover(name)):
            return False
        return not (self.artists and along.is_the_artists(name))

    def takes_folder(self, folder: Path) -> bool:
        """One with other music in it stays where it is, or that some comes into just now."""
        return not self.among and not along.stays(folder) and not _in_use(folder)

    def all_legible(self) -> None:
        """Refuses to move an album with anything that goes with it, a booklet perhaps, whose
        name can't be read: no record can be kept of it, and it would be left behind. The user
        names it."""
        here = self.here
        if here == self.root:
            return
        for at, folders, names in os.walk(here):
            inside = Path(at) != here and Path(at).name not in self.pieces
            for name in (*folders, *names):
                music = os.path.splitext(name)[1].lower() in matching.AUDIO
                if not legible(name) and (inside or not self.among or music):
                    told = as_told((Path(at) / name).relative_to(here).as_posix())
                    raise Refused(
                        f"The name of “{told}” in its folder is in an old character set and "
                        "can’t be read. Rename it first.",
                        "names" if music else "name",
                    )
            if Path(at) == here:
                folders[:] = [f for f in folders if f in self.pieces or self.takes_folder(here / f)]


def _others(
    album: Album,
    here: Path,
    new: Path,
    copy: bool,
    planned: set[Path],
    goes: Along,
    root: Path | None = None,
    params: Mapping[str, Any] = MappingProxyType({}),
    discs: Mapping[Path, Path] = MappingProxyType({}),
) -> Counter[str]:
    """_extras, with nothing else on its way; then of the album's disc folders, if it has any
    (_of_the_discs)."""
    copier = copying.Copier(album.copied, album.coming) if copy else None
    try:
        went: Counter[str] = Counter()
        if new != here:
            went.update(_extras(album, here, new, copier, planned, goes, set(discs)))
        if root:
            went.update(_of_the_discs(album, root, params, discs, copier, planned, goes))
        return went
    finally:
        if copier is not None:
            copier.finish()


def _of_the_discs(
    album: Album,
    root: Path,
    params: Mapping[str, Any],
    discs: Mapping[Path, Path],
    copier: copying.Copier | None,
    planned: set[Path],
    of: Along,
) -> Counter[str]:
    """What else the disc folders of an album hold goes into the folder their tracks go to
    (discs: each with that), the first disc's before the second's, whose cover isn't to be the
    album's; nor is the first one's, where the album had one of its own beside its discs (of).
    All of it is the album's, whatever else lies beside the discs."""
    went: Counter[str] = Counter()
    # Gone along already, it is known by where it was.
    beside = [p.name for p in album.went if p.parent == of.here]
    own = cover_file(beside) is not None
    for n, (piece, new) in enumerate(discs.items()):
        if piece != new:
            goes = Along(piece, root, params, own=True)
            went.update(_extras(album, piece, new, copier, planned, goes, later=own or n > 0))
    return went


def _files_in(folder: Path) -> list[str]:
    return [name for _, _, names in os.walk(folder) for name in names]


def _extras(
    album: Album,
    here: Path,
    new: Path,
    copier: copying.Copier | None,
    planned: set[Path],
    goes: Along,
    pieces: Collection[Path] = (),
    later: bool = False,
) -> Counter[str]:
    """What else the album's folder holds goes with it: covers, booklets and other files
    that aren't audio, and subfolders without music; how many of each kind. A name taken in the
    new folder, as by the other disc's cover, gets a number: nothing of the album is left behind
    (decision 0092). Audio files that fit no track of the album stay where they are, with their
    lyrics files (0072). Nothing goes from the library's own folder, whose other contents
    aren't this album's; from one with other albums only a cover (Along); and the album's own
    tracks, written already, never go twice (a copy leaves them in place under their old
    names). later: of a disc that isn't the first, as one is that joins its album's folder: its
    cover gets a number where there is one already, of whatever name, or players and Library
    would show it as the album's."""
    went: Counter[str] = Counter()
    if here == goes.root:
        return went
    held = copier.names(new) if copier is not None else os.listdir(new) if new.is_dir() else ()
    covered = (later or new in here.parents) and cover_file(held) is not None
    stray = {
        path
        for name in os.listdir(here)
        if Path(name).suffix.lower() in matching.AUDIO and here / name not in planned
        for path in (here / name, *(side for side, _ in _sidecars_of(here / name)))
    }
    for name in sorted(os.listdir(here)):
        source, dest = here / name, new / name
        if writing.is_temp(name) or source.is_symlink():
            continue
        if source in planned or source in stray or source in pieces:
            continue
        if source == new or source in new.parents:
            continue
        folder = source.is_dir()
        if not (goes.takes_folder(source) if folder else source.is_file() and goes.takes(name)):
            continue
        there = copier.names(new) if copier is not None else set()
        second = covered and not folder and _kind(name) == "covers"
        if second or name in there or os.path.lexists(dest):
            if copier is None and writing.itself(source, dest):
                continue  # its folder got other capitals, on a disk that ignores them
            # Another disc's cover that is the same file goes once; it may be on its way yet.
            if copier is not None and _alike(source, copier.coming.get(dest, dest)):
                album.went.add(source)
                continue
            dest = new / numbered(name, {name} | there | set(os.listdir(new)))
        if copier is not None and folder:
            names = _copy_folder(album, copier, source, dest)
        elif copier is not None:
            copier.add(source, dest)
            names = [name]
        else:
            names = _files_in(source) if folder else [name]
            (_move_folder if folder else _move_file)(album, source, dest)
        album.went.add(source)
        went.update(_kind(n, inside=folder) for n in names)
    return went


def _artists_home(params: Mapping[str, Any], target: Path, new: Path) -> str:
    """The artist's folder an album lands in, by the library's names (template); '' where they
    have none. Not told the names, it is the one the album's folder is in, be it the library's
    own, as it was up to release candidate 31."""
    to = _folder_of(target, new)
    if params.get("template") is None:
        return to.rpartition("/")[0] or "."
    return along.artists_folder(str(params["template"]), to)


def _artists_old(root: Path, params: Mapping[str, Any]) -> Path | None:
    """The artist's folder an album leaves, or is copied from: the outermost of those it is in
    that is known to be, or that has a file called as an artist's (Libraries.theirs)."""
    for folder, known in reversed(params.get("theirs") or []):
        at: Path = root / str(folder)
        if at.is_dir() and (known or any(along.is_the_artists(n) for n in os.listdir(at))):
            return at
    return None


def _in_use(folder: Path) -> bool:
    """Whether something is being written in a folder just now, however deep in it: a hidden
    file of the curator's not older than ten minutes (LEFT), as that of a picture. Albums on
    their way are told by Around."""
    since = time.time() - LEFT
    for at, _, names in os.walk(folder):
        with contextlib.suppress(FileNotFoundError):
            hidden = (Path(at) / n for n in names if writing.is_temp(n))
            if any(path.lstat().st_ctime >= since for path in hidden):
                return True
    return False


def _of_the_artist(
    album: Album,
    here: Path,
    target: Path,
    new: Path,
    copier: copying.Copier,
    params: Mapping[str, Any],
    rest: dict[str, Any],
) -> int:
    """The files of the artist's folder an album is copied from, such as the artist's picture
    and biography, go into the artist's folder it lands in, with the first of the artist's
    albums, but for any there already (decision 0104). Where the library's names have no folder
    for an artist they stay, and that is told (rest); and so are a box set's own files, which
    lie around the album inside the artist's folder. Tracks beside them may be what a picture
    there is of."""
    root = Path(params["root"])
    at = _artists_old(root, params)
    for around in here.parents if at is not None else ():
        if at not in around.parents:
            break
        if n := _unnamed_in(around):
            rest[_folder_of(root, around)] = [n, ""]
    if at != here.parent:
        return 0
    if any(Path(n).suffix.lower() in matching.AUDIO for n in os.listdir(here.parent)):
        return 0
    files = [
        path
        for path in sorted(here.parent.iterdir())
        if path.is_file() and not path.is_symlink() and not left_out(path.name)
    ]
    home = _artists_home(params, target, new)
    if not home:
        if files:
            rest[_folder_of(root, here.parent)] = [len(files), "names"]
        return 0
    files = [path for path in files if not _is_taken(target / home / path.name)]
    for path in files:
        copier.add(path, target / home / path.name, more={"of_the_artist": True})
    return len(files)


def _left(
    album: Album,
    root: Path,
    target: Path,
    here: Path,
    new: Path,
    params: Mapping[str, Any],
    rest: dict[str, Any],
) -> int:
    """An album has left its folder: that goes once empty, and, with the last of an artist's
    albums, what else is in the artist's old one goes along; how many files."""
    at = _artists_old(root, params)
    if at is not None:
        # Before it lets go of them: another that is the last to leave takes along what is there,
        # the empty folder too.
        _tidy(album, here, at)
    with album.around.alone(_folder_of(root, at) if at is not None else ""):
        _tidy(album, next(f for f in (here, *here.parents) if f.is_dir()), root)
        # Another that was the last to leave may have emptied it while this one waited.
        at = at if at is not None and at.is_dir() else None
        went = _with_the_artist(album, root, target, here, new, params, rest, at)
    album.around.take()
    return went


def _with_the_artist(
    album: Album,
    root: Path,
    target: Path,
    here: Path,
    new: Path,
    params: Mapping[str, Any],
    rest: dict[str, Any],
    at: Path | None,
) -> int:
    """What is in the artist's old folder (at) goes to the artist's new one with the last album that
    leaves it, whoever put it there, and the empty folder goes; but for a name there already, or
    one that can't be read, of which no record can be kept. It stayed alone in the old one, and
    the artist had no picture (review of release candidate 31). Folders in it go where it has
    the artist's name, or they are called as an artist's: another may be anything, as only its
    albums said whose it is. Where the names have no folder for an artist, all of it stays. What
    stays is told (rest)."""
    home = _artists_home(params, target, new)
    went = 0
    leaves = at is not None and at != root and not (home and at == target / home)
    if at is not None and leaves and not _has_albums(at):  # else the last of them says what stays
        music = along.holds(at, along.ANY) or _in_use(at)
        named = along.is_named_for(at.name, [c.get("names") or {} for c in params["changes"]])
        for path in sorted(at.iterdir()) if home and not music else ():
            # What a system keeps there for itself goes too, untold, or the folder would stay.
            own = left_out(path.name)
            if path.is_symlink() or writing.is_temp(path.name) or not _all_legible(path):
                continue
            if not _can_go(path):
                continue
            if path.is_dir() and not (named or own or along.is_an_artists_folder(path.name)):
                continue
            if _is_taken(target / home / path.name):
                continue
            n = 0 if own else len(_files_in(path)) if path.is_dir() else 1
            # A folder file by file: one that held albums, as a box set's did, is made again as
            # the first of them is undone, and it couldn't go back whole.
            inside = list(path.rglob("*")) if path.is_dir() else []
            whole = not inside or any(p.is_symlink() for p in inside)
            move = _move_file if path.is_file() else _move_folder if whole else _move_inside
            try:
                move(album, path, target / home / path.name)
            except (PermissionError, writing.NotRemoved) as error:
                log.info("Beside an artist's albums, not the curator's to move: %s", error.strerror)
                continue
            went += n
        _tidy(album, at, root)
        rest[_folder_of(root, at)] = [_unnamed_in(at, True), "" if home or music else "names"]
    # A box set's own files, or those beside an album's copies: around the album, but inside
    # the artist's folder, the old one or the new.
    outer = at or target / home
    for around in here.parents if at or home else ():
        if outer not in around.parents or _has_albums(around):
            break
        if n := _unnamed_in(around, True):
            rest[_folder_of(root, around)] = [n, ""]
    return went


def _can_go(path: Path) -> bool:
    """Whether a folder may be taken away with all in it: another program's, as a media server's
    pictures of an artist, may be one the curator can read and not change. A file goes by the
    rights of the folder it is in."""
    if not path.is_dir():
        return True
    inside = (Path(at) / name for at, folders, _ in os.walk(path) for name in folders)
    return all(f.is_symlink() or os.access(f, os.R_OK | os.W_OK | os.X_OK) for f in (path, *inside))


def _has_albums(folder: Path) -> bool:
    """Whether a folder has an album the library lists: none in a folder whose name can't be
    read, nor of files with such names."""
    for _, folders, names in os.walk(folder):
        folders[:] = [f for f in folders if not left_out(f)]
        if any(Path(n).suffix.lower() in matching.AUDIO and not left_out(n) for n in names):
            return True
    return False


def _all_legible(path: Path) -> bool:
    """Whether a file's name, or a folder's and all in it, can be read."""
    return legible(path.name) and all(
        legible(name) for _, folders, names in os.walk(path) for name in (*folders, *names)
    )


def _unnamed_in(folder: Path, all_in_it: bool = False) -> int:
    """How many files there are in a folder but for music and what goes with that; also those
    whose names can't be read, but not what a system keeps there. all_in_it: those of folders
    with music in them too, where the library has no album there any more."""
    if not folder.is_dir():
        return 0
    n = 0
    for path in sorted(folder.iterdir()):
        if path.is_symlink() or not _is_anyones(path.name):
            continue
        if path.is_dir() and (all_in_it or not along.holds(path, along.ANY)):
            kept = filter(_is_anyones, _files_in(path))
            n += sum(Path(name).suffix.lower() not in along.ANY for name in kept)
        elif path.is_dir():
            continue
        elif path.suffix.lower() not in along.ANY:
            n += 1
    return n


def _is_anyones(name: str) -> bool:
    return not legible(name) or not (left_out(name) or writing.is_temp(name))


def _told_rest(
    rest: dict[str, Any], subject: str, goes: Along, album: Album, stays: bool = False
) -> None:
    """How much of what is in the album's old folder, but for music, didn't go with it; or in
    its disc folders alone, where the album keeps its folder (stays)."""
    if subject in rest or goes.here == goes.root:
        return
    left = 0
    for folder in (goes.here, *(goes.here / piece for piece in sorted(goes.pieces))):
        if not folder.is_dir() or (stays and folder == goes.here):
            continue
        lyrics = {
            side
            for name in os.listdir(folder)
            if Path(name).suffix.lower() in matching.AUDIO
            for side, _ in _sidecars_of(folder / name)
        }
        went = album.went | album.sidecars | lyrics
        gone = sum(
            len(_files_in(path)) if path.is_dir() else 1
            for path in went
            if path.parent == folder and path.exists()
        )
        inside = sum(_unnamed_in(folder / piece) for piece in goes.pieces if folder == goes.here)
        left += max(_unnamed_in(folder) - gone - inside, 0)
    if left:
        rest[subject] = [left, ""]


def _lists_renamed(
    album: Album,
    plan: Sequence[Mapping[str, Any]],
    here: Path,
    pieces: Sequence[Path],
    root: Path,
) -> dict[str, Any]:
    """The cue sheets and playlists that came with an album, or stay in its old folder, name its
    files as they are called now (lists.py); how many were corrected (lists), and the names of
    those that couldn't be opened or written, as another user's may be: they are left as they
    are, and hold nothing up (unread_lists); so is one whose own name can't be read, of which
    no record can be kept. What each held is kept for Undo. The library's own
    folder is no album's: its playlists are of anything."""
    went = {str(p["source"]): str(p["dest"]) for p in plan if p["dest"] != p["source"]}
    if not went:
        return {}
    came = {
        Path(r["path_after"]): Path(r["path_before"] or r["detail"].get("of") or r["path_after"])
        for r in album.done
        if r["action"] in ("move", "copy") and r["path_after"]
    }
    # A folder that went whole, such as one of scans, is no place for a list of the album's.
    found = {p: was for p, was in came.items() if p.suffix.lower() in lists.ENDINGS}
    # One left in another library's folder stays as it is: the two may be mounted apart.
    for folder in (here, *pieces) if album.root is not None else ():
        for name in sorted(os.listdir(folder)) if folder.is_dir() and folder != root else ():
            # By one name each, also where the folder only got other capitals: its record is
            # found by the name it has now.
            if Path(name).suffix.lower() in lists.ENDINGS and not any(
                writing.itself(folder / name, path) for path in found
            ):
                found[folder / name] = folder / name
    moved = lists.Moved(went, str(root))
    corrected, unread = 0, []
    for path, was in sorted(found.items()):
        if path.is_symlink() or not path.is_file() or path.stat().st_size > lists.LARGEST:
            continue
        try:
            held = path.read_bytes()
        except OSError as error:
            log.info("A list can't be read: %s", error.strerror)
            unread.append(as_told(path.name))
            continue
        ending = path.suffix.lower()
        now = lists.renamed(held, ending, moved, str(was.parent), str(path.parent))
        if now is None or now == held:
            continue
        if not legible(path.name):
            unread.append(as_told(path.name))
            continue
        old = hashlib.sha256(held).hexdigest()
        record = album.keep("file", path, path, {"replaced": old}, pieces={old: held})
        try:
            with album.written_anew(path, path):
                writing.write_new(path, now, path, over=True)
        except PermissionError as error:
            log.info("A list can't be written: %s", error.strerror)
            album.not_made([record])
            unread.append(path.name)
            continue
        album.written(record, path, {"sha_after": hashlib.sha256(now).hexdigest()})
        corrected += 1
    out: dict[str, Any] = {"lists": corrected} if corrected else {}
    return out | ({"unread_lists": unread} if unread else {})


def _cover_file(album: Album, path: Path, data: bytes) -> str | None:
    """Save the cover in the album's folder; an older file of that name is kept for undo."""
    digest = hashlib.sha256(data).hexdigest()
    old = None
    if path.exists():
        current = path.read_bytes()
        if current == data:
            _one_cover_file(album, path)
            return path.name
        old = hashlib.sha256(current).hexdigest()
        record = album.keep("cover", path, path, {"replaced": old}, pieces={old: current})
    else:
        record = album.keep("cover", None, path, {})
    # Readable as the album's files are, not only by the service (George, 16 December 2026).
    writing.write_new(path, data, path if old else _first_audio(path.parent), over=True)
    album.written(record, path, {"sha_after": digest})
    _one_cover_file(album, path)
    return path.name


def _one_cover_file(album: Album, path: Path) -> None:
    """One cover file: an older one in the other format (cover.png beside cover.jpg) would
    show instead in some players (rc.13 walk). Kept in the undo record; Undo puts it back."""
    for other in sorted(path.parent.iterdir()):
        if (
            other.name != path.name
            and other.name.lower() in COVER_NAMES
            and other.is_file()
            and not writing.itself(other, path)
        ):
            data_old = other.read_bytes()
            sha_old = hashlib.sha256(data_old).hexdigest()
            detail = {"replaced": sha_old, "rights": writing.rights(other)}
            gone = album.keep("cover", other, other, detail, pieces={sha_old: data_old})
            other.unlink()
            album.written(gone, other, {"sha_after": None})


def _first_audio(folder: Path) -> Path | None:
    for name in sorted(os.listdir(folder)):
        if not left_out(name) and Path(name).suffix.lower() in matching.AUDIO:
            return folder / name
    return None


def _tidy(album: Album, here: Path, root: Path) -> None:
    """Remove the album's old folder once empty, and its parents up to the library's
    own folder, which is never removed."""
    folder = here
    moved = [Path(r["path_before"]) for r in album.done if r["path_before"]]
    while (
        folder != root
        and root in folder.parents
        and _only_leftovers(folder, moved)
        and not any(folder.iterdir())
    ):
        rights = folder.stat()
        was = {"mode": stat.S_IMODE(rights.st_mode), "uid": rights.st_uid, "gid": rights.st_gid}
        record = album.keep("folder", folder, None, {"made": False, "was": was})
        try:
            folder.rmdir()
        except OSError as error:
            if error.errno not in (errno.ENOTEMPTY, errno.EEXIST, errno.ENOENT):
                raise
            # Something came into it just now, such as the artist's picture: it stays.
            album.not_made([record])
            return
        album.written(record, folder, {})
        folder = folder.parent


def _roots(params: Mapping[str, Any]) -> undoing.Roots:
    """The folders of the libraries an apply writes in, and whether each is to have albums: the
    one this goes into, if it had any (had); the one it comes from, if it stays there, as the
    last album moved out leaves it empty."""
    had = {"target": bool(params.get("had", True)), "root": params.get("mode") != "move"}
    given = {str(params[which]): has for which, has in had.items() if params.get(which)}
    return undoing.Roots(list(given.items()))


# How long a hidden file hasn't changed, in seconds, before it is taken for one left behind:
# another job may be writing it.
LEFT = 600.0


def _only_leftovers(folder: Path, moved: Iterable[Path] = ()) -> bool:
    """Whether a folder holds nothing but what the curator's own writing left hidden there when
    it broke off, if anything; that goes, but for hidden music, which may be a track's only
    copy: only one of a file that was moved from here."""
    if not folder.is_dir():
        return False
    there, since = list(folder.iterdir()), time.time() - LEFT
    if not all(
        writing.is_temp(path.name) and path.is_file() and path.stat().st_ctime < since
        for path in there
    ):
        return False
    known = {name for path in moved for name in writing.hidden_names(path)} if there else set()
    for path in there:
        if writing.ending_of_temp(path.name) not in matching.AUDIO or path in known:
            writing.gone(path)
    return True


def _being_made(folder: Path) -> bool:
    """Whether files are being written into a folder just now, as another job may: it has no
    music yet, and will."""
    since = time.time() - LEFT
    return folder.is_dir() and any(
        writing.is_temp(path.name) and path.is_file() and path.stat().st_ctime >= since
        for path in folder.iterdir()
    )


def _hidden_gone(
    records: Iterable[Mapping[str, Any]], making: Iterable[Sequence[str]] = ()
) -> None:
    """What a stop left of an album's files under the hidden name each had while it was written:
    by the names its records give, and those that were being copied, each with what it is of
    (making). None that may be a track's only copy: one that was moved has its name again
    (_out_of_hiding), and one that was copied goes only while what it is of is there."""
    records = list(records)
    for record in records:
        _out_of_hiding(record)
    known: dict[str, str | None] = {}
    for record in (r for r in records if r["action"] != "folder"):
        detail = record["detail"]
        places = (record["path_before"], record["path_after"], detail.get("to"))
        of = str(detail.get("of") or "") if record["action"] == "copy" else None
        known.update({str(place): of for place in places if place})
        if at := (detail.get("next") or {}).get("at"):
            known.setdefault(str(at), None)
    known.update({str(dest): str(source) for dest, source in making})
    for place, of in known.items():
        if of is not None and not os.path.isfile(of):
            continue
        for hidden in writing.hidden_names(Path(place)):
            # Also one that was being written whole beside that (replay._tags).
            for left in (*writing.hidden_names(hidden), hidden):
                if os.path.lexists(left) and not left.is_dir():
                    writing.gone(left)


def _unfinished_gone(records: Sequence[dict[str, Any]], copied: Mapping[str, Any]) -> None:
    """The same of copies that were never finished, and that nothing tells of, as versions before
    this one didn't note them: hidden files beside an album's copies, long left, each all or the
    beginning of a file that is in the folder it was copied from. Any other stays: it may be the
    only copy of something that was moved."""
    since, root = time.time() - LEFT, Path(copied["root"])
    originals: list[Path] | None = None
    for folder in {Path(r["path_after"]).parent for r in undoing.copies(records)}:
        for name in os.listdir(folder) if folder.is_dir() else ():
            hidden = folder / name
            if not writing.is_temp(name) or hidden.is_symlink() or not hidden.is_file():
                continue
            if hidden.stat().st_ctime >= since:
                continue  # another job may be at it
            if originals is None:
                places = [root / f for f in copied["folders"]]
                originals = [p for f in places if f.is_dir() for p in f.iterdir() if p.is_file()]
            ending = writing.ending_of_temp(name)
            alike = (p for p in originals if p.suffix.lower() == ending)
            if any(undoing.begun_of(hidden, original) for original in alike):
                writing.gone(hidden)


def _half_made_gone(
    begun: list[dict[str, Any]], making: Iterable[Sequence[str]] | None = None
) -> None:
    """The files that were being made in an album's new folder as it was cut off, but for one
    that is a track's only copy: that has its name again. making: those that were being copied,
    where that was noted (Jobs.kept_with)."""
    _hidden_gone(begun, making or ())
    for record in begun if making is None else ():
        if record["action"] == "folder" and record["path_after"]:
            here = Path(record["path_after"])
            for name in os.listdir(here) if here.is_dir() else ():
                if writing.is_temp(name) and (here / name).is_file():
                    (here / name).unlink()


def _taken_back(
    begun: list[dict[str, Any]],
    images: Mapping[str, bytes],
    slots: SlotClient,
    params: Mapping[str, Any] = MappingProxyType({}),
) -> None:
    """What was written of an album when the curator stopped half way through it, put back
    before it is written again (decision 0104). It was taken for another album that was there
    already, and half of it stayed. Where something keeps it from that, the album is left as
    it is, its records too."""
    _half_made_gone(begun, params.get("making"))
    if not begun:
        return
    # An older record doesn't say what its copy is of.
    if any(r["action"] == "copy" and not r["detail"].get("of") for r in begun):
        folder = str(begun[0]["folder"])
        inside = [f"{folder}/{p}" if folder else p for p in params.get("pieces") or []]
        others = [str(c["folder"]) for c in params.get("changes") or [] if "folder" in c]
        folders = [folder, *inside, *others]
        of = {"root": params["root"], "had": True, "folder": folder, "folders": folders}
        if why := undoing.only_copy(begun, of):
            raise Refused(f"What was copied of it before the curator stopped stays: {why}", "disk")
    told = (_starting(slots), _roots(params), _marking(slots))
    results = undo_records(begun, images, *told, across=_across(slots), going=_going(slots))
    slots.call("undo.marked", results)
    if why := next((r["note"] for r in results if r["outcome"] == AGAIN and r["note"]), ""):
        raise Refused(
            f"What was written of it before the curator stopped couldn’t be put back: {why}. "
            "Undo, in the album’s Changes, tries that again.",
            "disk",
        )


def _starting(slots: SlotClient) -> Callable[[int], None]:
    return lambda record: slots.call("undo.starting", record)


def _across(slots: SlotClient) -> Callable[[int], None]:
    return lambda record: slots.call("undo.across", record)


def _going(slots: SlotClient) -> Callable[[list[int]], None]:
    return lambda records: slots.call("undo.going", records)


def _marking(slots: SlotClient) -> Callable[[dict[str, Any]], None]:
    return lambda result: slots.call("undo.marked", [result])


def _why_again(error: Exception) -> str:
    """What keeps a file from being put back for now, in words, without its name."""
    if isinstance(error, KeyError):
        return "the picture kept of it for Undo isn’t there any more"
    if isinstance(error, OSError) and error.errno is not None:
        return _DISK.get(error.errno) or f"the disk gave an error ({error.strerror})"
    return f"{type(error).__name__}: {error}"


def undo_records(
    records: list[dict[str, Any]],
    images: Mapping[str, bytes],
    starting: Callable[[int], None] = lambda _record: None,
    roots: undoing.Roots | None = None,
    done: Callable[[dict[str, Any]], None] | None = None,
    sha: Callable[[Path], str] = undoing.sha_of,
    across: Callable[[int], None] = lambda _record: None,
    originals: Mapping[str, Path] | None = None,
    going: Callable[[list[int]], None] = lambda _records: None,
    curators: Mapping[str, Sequence[Mapping[str, str]]] | None = None,
    took: Collection[int] = (),
    went: list[str] | None = None,
    weigh: Callable[[Path, Path], str] | None = None,
) -> list[dict[str, Any]]:
    """Put back what records say was changed, newest first. Folders the change made go
    once they are empty. A record is given up ("left") only where its file really is another
    one now, or was deleted: where something passing keeps it from being put back, it is to be
    tried again. starting: told of a record before a file is written into (0106); done: told of
    one put back whose file another record is about too, so that a stop in between doesn't take
    the one for the other. sha: a file's checksum, read already or not. across: told of a
    record before its file goes to another disk, where a stop may leave it in both places.
    originals: of each copy, where it was looked for (undoing.originals). going: told of the
    records whose files are deleted, before the first is: one that a stop leaves without is gone
    by this, and not by the user. weigh: why a copy whose music is no longer its original's (the
    second) stays, '' where it may go; without it, every one does. What was copied beside music
    that stays, such as its cover, stays with it. curators: the curator's own files in the folders
    the change made, by folder (the artist's picture and biography): they go with the folder where
    nothing else is in it, each only while it is as written. took: the records of files the curator
    took away itself since, which are no loss: they count as put back. went: given the folders
    whose files of an artist's were deleted."""
    roots = roots or undoing.Roots()
    for record in records:
        _out_of_hiding(record)
    about = Counter(p for record in records for p in _paths(record))
    copied = {r["path_after"] for r in records if r["action"] == "copy"} if originals else set()
    if goes := [r["id"] for r in records if _goes(r) and os.path.lexists(r["path_after"])]:
        going(goes)
    beside = not undoing.copies(records)
    made: list[dict[str, Any]] = []
    # The files something kept from being put back for now: what was done to one before that
    # waits too, or the next try would look for it where it no longer is.
    stuck: set[str] = set()
    music = {str(r["path_after"]) for r in undoing.copies(records)}
    stays: set[str] = set()  # the copies of music that aren't as they were written

    def back(record: dict[str, Any]) -> dict[str, Any]:
        if record["detail"].get("done") or (
            record["id"] in took
            and not os.path.lexists(record["path_after"])
            and not os.path.lexists(record["path_before"])
        ):  # from under later changes, before a stop; or taken away by the curator itself
            return {"id": record["id"], "outcome": "undone", "note": ""}
        after = Path(record["path_after"] or record["path_before"])
        if record["action"] == "file" and str(after) in copied and not after.exists():
            # A list the user took out of the copy: it isn't put back for the copy to go.
            return {"id": record["id"], "outcome": "undone", "note": not_there(after, record)}
        if str(after) not in music and _goes(record) and _stays_beside(after, music, stays):
            return {"id": record["id"], "outcome": "left", "note": ""}
        if any(p in stuck for p in _with_above(_paths(record))):
            stuck.update(_paths(record))
            return {"id": record["id"], "outcome": AGAIN, "note": ""}
        try:
            told = partial(across, record["id"])
            outcome, note = _undo(
                record, images, starting, roots, sha, told, originals, beside, weigh
            )
        except writing.AudioChanged:
            name = Path(record["path_after"] or record["path_before"]).name
            outcome, note = "left", f"{name} changed since it was written, so it was left as it is."
        except Exception as error:
            outcome, note = AGAIN, _why_again(error)
        if outcome == AGAIN:
            stuck.update(_paths(record))
        elif outcome == "left" and str(after) in music:
            stays.add(str(after))
        result = {"id": record["id"], "outcome": outcome, "note": note}
        if outcome == AGAIN:
            result["file"] = after.name  # so that what couldn't be put back is named
        if record["action"] == "folder":
            result["folder"] = True
        elif outcome == "undone" and _stays_with(record, after):
            # The artist's, there for another album still: that one takes it away.
            of = (originals or {}).get(str(after))
            result |= {"stays": str(after.parent), "of": str(of) if of else None}
        # Told at once where a stop would have the next try look for it in vain: another record
        # is about the same file, or about the folder it lies in, or it is deleted by this.
        mine = _paths(record)
        shared = any(about[p] > 1 for p in mine) or any(about[p] for p in _with_above(mine) - mine)
        goes = record["action"] in ("copy", "cover", "file")
        if done is not None and outcome == "undone" and (shared or goes) and "stays" not in result:
            done(result)
        return result

    # Files whose tags were written where they are, and nothing else done to them: side by
    # side, as they were written (decision 0110).
    apart = _only_tags(records)
    results = _side_by_side(back, apart)
    rest = [r for r in records if not any(r is one for one in apart)]

    # The folders it had left first, with the rights they had: also one that an earlier write
    # had left, undone from under this one. What was copied beside music comes after it, as it
    # stays with one that does; and last the artist's files: they stay while another album of the
    # artist's is there.
    def order(record: dict[str, Any]) -> int:
        if left_empty(record):
            return 0
        if record["detail"].get("of_the_artist"):
            return 3
        return 1 if not music or str(record["path_after"]) in music else 2

    for record in _in_turn(sorted(rest, key=order)):
        if record["action"] == "folder" and record["detail"].get("made") and record["path_after"]:
            made.append(record)
        else:
            results.append(back(record))
    whole = all(r["outcome"] != AGAIN for r in results)
    _list_follows(rest, results)
    if whole:
        _not_needed(rest)
    for record in sorted(made, key=lambda r: len(Path(r["path_after"]).parts), reverse=True):
        at = str(record["path_after"])
        if whole and _curators_gone(Path(at), (curators or {}).get(at)) and went is not None:
            went.append(at)
        results.append(_folder_gone(record, whole))
        whole = whole and results[-1]["outcome"] != AGAIN  # nor is the one it lies in empty
    return results


def _stays_beside(path: Path, music: Collection[str], stays: Collection[str]) -> bool:
    """Whether a file copied beside music stays with one that does (undo_records); not the lyrics
    of one that went, which has its name."""
    of = [m for m in music if os.path.dirname(m) == str(path.parent)]
    if not any(m in stays for m in of):
        return False
    named = [m for m in of if path.name.startswith(f"{Path(m).stem}.")]
    return not named or any(m in stays for m in named)


def _as_far(
    records: Sequence[dict[str, Any]], roots: undoing.Roots, why: str
) -> list[dict[str, Any]]:
    """What putting records back came to where it was given up on half way: told by the files
    themselves, and nothing is changed. Those that aren't back are to be tried again (why)."""
    results = []
    for record in records:
        after = Path(record["path_after"] or record["path_before"])
        folder, back = record["action"] == "folder", not roots.away(after) and _is_back(record)
        result = {"id": record["id"], "outcome": "undone" if back else AGAIN, "note": ""}
        if folder:
            result |= {"folder": True}
            result |= {"went": True} if back and record["detail"].get("made") else {}
        elif not back:
            result |= {"note": why, "file": after.name}
        results.append(result)
    return results


def _is_back(record: Mapping[str, Any]) -> bool:
    """Whether what a record says was changed is as it was before, by what is there."""
    action, detail = record["action"], record["detail"]
    before, after = record["path_before"], record["path_after"]
    gone = after is None or after == before or not os.path.lexists(after)
    if detail.get("done"):
        return True
    if action == "folder":
        return not undoing.respelt(record) and (gone if after else os.path.isdir(before))
    if action == "copy":
        return gone
    if action == "move":
        return gone and before is not None and os.path.lexists(before)
    if action == "tags":
        there = before is not None and os.path.isfile(before)
        return bool(gone and there and _as_before(Path(before), detail))
    if action in ("cover", "file") and after:
        now = _sha(Path(after)) if os.path.isfile(after) else None
        return bool(now == detail.get("replaced"))
    return False


def _stays_with(record: Mapping[str, Any], after: Path) -> bool:
    """Whether a file of the artist's, copied with an album, is there for another still."""
    of_the_artist = bool(record["detail"].get("of_the_artist"))
    return of_the_artist and after.exists() and _has_audio(after.parent)


def left_empty(record: Mapping[str, Any]) -> bool:
    """Whether a record is of a folder taken away once it was empty."""
    left = record["action"] == "folder" and not record["detail"].get("made")
    return bool(left and record["path_before"] and not undoing.respelt(record))


def _in_turn(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The records of files with new names, so that none goes back to a name another of them
    still has: they weren't always kept in the order the names were given."""

    def names(record: dict[str, Any]) -> tuple[str, str]:
        carries = record["action"] in ("tags", "move") and record["path_before"]
        after = record["path_after"] or record["detail"].get("to")
        return (str(record["path_before"]), str(after)) if carries and after else ("", "")

    held = Counter(after for before, after in map(names, records) if after != before)
    out, pending = [], list(records)
    while pending:
        turn = next(
            (
                i
                for i, r in enumerate(pending)
                if names(r)[0] == names(r)[1] or not held[names(r)[0]]
            ),
            0,
        )
        record = pending.pop(turn)
        if names(record)[0] != names(record)[1]:
            held[names(record)[1]] -= 1
        out.append(record)
    return out


def _not_needed(records: Sequence[Mapping[str, Any]]) -> None:
    """Folders made again that nothing went back into: what was in them is elsewhere since."""
    again = [Path(r["path_before"]) for r in records if left_empty(r)]
    for folder in sorted(again, key=lambda f: len(f.parts), reverse=True):
        with contextlib.suppress(OSError):
            folder.rmdir()


def _curators_gone(folder: Path, files: Sequence[Mapping[str, str]] | None) -> bool:
    """The curator's own files of an artist go from the folder an album made, where nothing else
    is in it and each is still as written: a folder that holds anything more, or a file the user
    changed, is left whole. Whether they went."""
    if not files or not folder.is_dir():
        return False
    try:
        there = {p.name: p for p in folder.iterdir()}
        ours = {f["name"]: f["sha256"] for f in files}
        if not there or any(
            n not in ours or not undoing.same_as(p, ours[n]) for n, p in there.items()
        ):
            return False
        for path in there.values():
            path.unlink()
    except OSError as error:
        log.info("The curator's files of an artist stay: %s", error.strerror)
        return False
    return True


def _folder_gone(record: Mapping[str, Any], whole: bool) -> dict[str, Any]:
    """A folder the change made, taken away where nothing is in it. Where something is, it is
    for the last album of those that came into it (stays); and, where the album isn't back
    whole, for the next try."""
    folder = Path(record["path_after"])
    result = {"id": record["id"], "outcome": "undone", "note": ""}
    try:
        folder.rmdir()
    except FileNotFoundError:
        pass
    except OSError as error:
        if not whole:
            return result | {"outcome": AGAIN}
        if error.errno not in (errno.ENOTEMPTY, errno.EEXIST):
            return result | {"outcome": AGAIN, "note": _why_again(error), "empty": True}
        return result | {"stays": str(folder), "folds": _as_spelt(folder) != folder}
    return result | {"went": True}


def _as_spelt(folder: Path) -> Path:
    """A folder with the capitals it has on the disk now, where that doesn't tell them apart."""
    out = Path(folder.anchor)
    for name in folder.parts[1:]:
        try:
            names = os.listdir(out)
        except OSError:
            names = [name]
        alike = (n for n in names if writing.alike(n) == writing.alike(name))
        out /= name if name in names else next(alike, name)
    return out


def _paths(record: Mapping[str, Any]) -> set[str]:
    """The files a record is about, by each name it gives."""
    if record["action"] == "folder":
        return set()
    to = record["detail"].get("to") if record["action"] == "tags" else None
    return {str(p) for p in (record["path_before"], record["path_after"], to) if p}


def _with_above(paths: set[str]) -> set[str]:
    """These paths, and the folders they are in."""
    return {str(p) for path in paths for p in (Path(path), *Path(path).parents)}


def _out_of_hiding(record: Mapping[str, Any]) -> None:
    """A file there only under the hidden name it was moved by, its original gone, as a power
    cut could leave it: it gets its name, and goes back from there."""
    if record["action"] not in ("move", "tags") and not undoing.respelt(record):
        return
    to = record["detail"].get("to")
    places = [Path(p) for p in (record["path_after"], to, record["path_before"]) if p]
    if any(os.path.lexists(place) for place in places):
        return
    for place in places:
        if (left := writing.hidden(place)) is not None:
            os.rename(left, place)
            return


def _in_the_way(current: Path, before: Path) -> bool:
    """Whether another file has the name one is to go back to."""
    return os.path.lexists(before) and not writing.itself(current, before)


def _only_tags(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The records of files written into where they are, that no other record is about."""
    about = Counter(p for record in records for p in _paths(record))
    return [
        r
        for r in records
        if r["action"] == "tags"
        and r["detail"].get("in_place")
        and len(mine := _paths(r)) == 1
        and all(about[p] == 1 for p in mine)
    ]


def _gone(path: Path, roots: undoing.Roots, what: str = "") -> tuple[str, str]:
    """A file that isn't there: deleted since, unless its library's folder isn't either."""
    if why := roots.away(path):
        return AGAIN, why
    return "left", f"{path.name} is gone{what}: it was deleted or moved since."


def _undo(
    record: dict[str, Any],
    images: Mapping[str, bytes],
    starting: Callable[[int], None],
    roots: undoing.Roots,
    sha: Callable[[Path], str],
    across: Callable[[], None],
    originals: Mapping[str, Path] | None = None,
    beside: bool = False,
    weigh: Callable[[Path, Path], str] | None = None,
) -> tuple[str, str]:
    action, detail, state = record["action"], record["detail"], record["state"]
    before = Path(record["path_before"]) if record["path_before"] else None
    after = Path(record["path_after"]) if record["path_after"] else None
    if action == "folder":
        if before and after and undoing.respelt(record):
            _capitals_back(before, after)
        elif before and not detail.get("made") and not before.exists():
            if why := roots.away(before):
                return AGAIN, why
            _folder_again(before, detail.get("was"))
        return "undone", ""
    if action == "tags" and before:
        return _undo_tags(record, before, after, images, starting, roots, across)
    if action == "copy" and after:
        return _copy_gone(after, detail, roots, sha, originals, beside, weigh)
    if action == "move" and before and after:
        return _moved_back(before, after, state, detail, roots, across)
    if action in ("cover", "file") and after:
        if state == "kept":
            # Cut off as it was written: the half of it that may be there isn't the user's.
            writing.gone(writing.beside(after))
        return _file_back(after, detail, state, images, roots)
    return "left", f"An undo record of an unknown kind ({action})."


def _capitals_back(before: Path, after: Path) -> None:
    """A folder's capitals as they were; where it has others than it was given, those are of
    another album's change since."""
    with contextlib.suppress(FileNotFoundError):
        if after.name in os.listdir(after.parent):
            writing.move(after, before)


def _goes(record: Mapping[str, Any]) -> bool:
    """Whether an Undo deletes what a write made."""
    detail = record["detail"]
    made = record["action"] in ("cover", "file") and not detail.get("replaced")
    known = record["action"] == "copy" or (made and detail.get("sha_after") is not None)
    return bool(known and record["path_after"] and not detail.get("going"))


def not_there(path: Path, record: Mapping[str, Any]) -> str:
    """That a file an Undo was to take away isn't where its records say: deleted since, or moved,
    which can't be told apart. '' where there was none, or a stop came as it was deleted."""
    if record["action"] != "copy" and record["detail"].get("sha_after") is None:
        return ""
    if record["detail"].get("going"):
        return ""
    return f"{path.name} isn’t there any more: it was deleted or moved since."


def folder_into(source: Path, target: Path) -> str:
    """A folder goes back to where another is now, as the album's own that came back before it:
    what it holds goes in there one by one. The names that are taken there."""
    taken = []
    for path in sorted(source.iterdir()):
        to = target / path.name
        if not os.path.lexists(to):
            writing.move(path, to)
        elif path.is_symlink() or to.is_symlink() or not (path.is_dir() and to.is_dir()):
            taken.append(path.name)
        elif inside := folder_into(path, to):
            taken.append(inside)
    with contextlib.suppress(OSError):
        source.rmdir()
        writing.settled(source.parent)
    return ", ".join(taken)


def _folder_again(folder: Path, was: Mapping[str, int] | None) -> list[Path]:
    """A folder that was removed once it was empty, with the rights and owner it had; which
    were made."""
    made = [f for f in (*reversed(folder.parents), folder) if not f.exists()]
    for each in made:
        writing.make_folder(each)
    if was:
        rights_again(folder, was)
    return made


def rights_again(folder: Path, was: Mapping[str, int]) -> None:
    writing.own(folder, was["uid"], was["gid"])
    with contextlib.suppress(PermissionError):
        os.chmod(folder, was["mode"])


def _copy_gone(
    after: Path,
    detail: Mapping[str, Any],
    roots: undoing.Roots,
    sha: Callable[[Path], str],
    originals: Mapping[str, Path] | None,
    beside: bool,
    weigh: Callable[[Path, Path], str] | None = None,
) -> tuple[str, str]:
    """A copy deleted. beside: it is the artist's picture, copied with another album, and this
    one was no copy. weigh: as undo_records has it."""
    if not after.exists():
        why = roots.away(after)
        return (
            (AGAIN, why)
            if why
            else ("undone", not_there(after, {"action": "copy", "detail": detail}))
        )
    if detail.get("of_the_artist") and _has_audio(after.parent):
        return "undone", ""
    # Looked at just before the copy goes, too: found before (originals), or as its record says.
    of = detail.get("of") if originals is None else originals.get(str(after), "")
    if of is not None and not (of and Path(of).is_file()):
        if beside:
            return "undone", ""  # nothing else of the write waits for it: it stays
        return AGAIN, f"the original of {after.name} isn’t there, so the copy stays"
    kept = detail.get("sha_after")
    ours = sha(after) == kept if kept else writing.examine(after).digest == detail.get("digest")
    if not ours:
        since = f"{after.name} changed since it was written, so it was left as it is."
        if weigh is None or not of or not undoing.is_music(after):
            return "left", since
        mark = undoing.mark_of(after)
        if why := weigh(after, Path(of)):
            return "left", why
        if undoing.mark_of(after) != mark:
            return "left", since  # while it was looked at
    after.unlink()
    return "undone", ""


def _weighed(
    read: undoing.Read, wrote: Mapping[str, Sequence[Sequence[Any]]], copy: Path, original: Path
) -> str:
    """Why a copy that isn't as it was written stays, where its original is found to be what it
    was as it was copied (undoing.originals). It is the user's where only its tags are other
    ones; and where its music is, such as a better recording put in its place, which may be
    nowhere else: unless it went bad, or a write of the curator's changed it, as an earlier
    version could. wrote: of each file, what was written to it since, oldest first: its audio
    before, and the whole file's checksum before and after."""
    theirs = read.music(original)
    if read.music(copy) == theirs:
        return f"{copy.name} changed since it was written, so it was left as it is."
    curators: set[str] = set()
    for audio, before, after in wrote.get(str(copy)) or ():
        if ("audio", audio) == theirs or before in curators:
            curators.add(after)
    if read.sha(copy) in curators or undoing.went_bad(copy, original, read):
        return ""
    return f"{copy.name} is other music than its original in {original.parent}, so it stays."


def _moved_back(
    before: Path,
    after: Path,
    state: str,
    detail: Mapping[str, Any],
    roots: undoing.Roots,
    across: Callable[[], None],
) -> tuple[str, str]:
    there, back = os.path.lexists(after), os.path.lexists(before)
    if before == after or (back and not there):
        return "undone", ""  # it never left, or is back
    if there and not _in_the_way(after, before):
        writing.move(after, before, across)
        return "undone", ""
    if not there:
        return _gone(after, roots)
    if detail.get("across") and undoing.twice(before, after):
        # Cut off between two disks: there already, and the other not yet gone.
        after.unlink()
        return "undone", ""
    links = after.is_symlink() or before.is_symlink()
    if state != "kept" and after.is_dir() and before.is_dir() and not links:
        taken = folder_into(after, before)
        return (
            ("left", f"{taken} couldn’t go back: another file has its old name.")
            if taken
            else ("undone", "")
        )
    if state == "kept" or (undoing.one_file(before, after) and not before.is_symlink()):
        # A move never goes onto another file: this one didn't begin.
        return "undone", ""
    return _name_taken()


def _name_taken() -> tuple[str, str]:
    """A file whose old name another file has by now: it stays as it is, and the Undo is offered
    again once the name is free."""
    return AGAIN, "another file has its old name"


def _file_back(
    after: Path,
    detail: Mapping[str, Any],
    state: str,
    images: Mapping[str, bytes],
    roots: undoing.Roots,
) -> tuple[str, str]:
    """A cover or a lyrics file the change made or replaced: gone, or what it replaced again."""
    replaced = detail.get("replaced")
    now = _sha(after) if after.exists() else None
    if now is not None and now == replaced:
        return "undone", ""  # back already
    if now is None and (why := roots.away(after)):
        return AGAIN, why
    if now is not None and state == "written" and now != detail.get("sha_after"):
        return "left", f"{after.name} changed since it was saved, so it was left as it is."
    if now is None and replaced and not after.parent.is_dir():
        return _gone(after, roots)
    if replaced:
        # With the rights the one there took over from it, or it had, or the music has.
        like = after if now is not None else _first_audio(after.parent)
        writing.write_new(after, images[replaced], like, over=True, had=detail.get("rights"))
    elif now is not None:
        after.unlink()
    else:
        return "undone", not_there(after, {"action": "file", "detail": detail})
    return "undone", ""


def _undo_tags(
    record: dict[str, Any],
    before: Path,
    after: Path | None,
    images: Mapping[str, bytes],
    starting: Callable[[int], None],
    roots: undoing.Roots,
    across: Callable[[], None],
) -> tuple[str, str]:
    detail = record["detail"]
    planned = Path(detail["to"]) if detail.get("to") else None
    half = bool(detail.get("across"))
    for place in (after, planned) if half else ():
        # Cut off between two disks: here already, or still, and the other not yet gone.
        if place and place != before and undoing.twice(before, place):
            place.unlink()
    now = after or planned or before
    never = record["state"] == "kept" or half or not now.exists()
    if now != before and before.exists() and never and _as_before(before, detail):
        if writing.itself(now, before):
            writing.move(now, before)  # its capitals may still be the new ones
        return "undone", ""  # it never left, or is back
    current = None
    for place in (after, planned, before):
        if place and place.exists():
            current = place
            break
    if current is None:
        return _gone(before, roots, ", so its tags couldn’t be put back")
    if detail.get("in_place"):
        return _undo_in_place(record, before, current, images, starting, across)
    whole = _sha(current)
    if whole == detail["sha_before"]:
        if current != before:
            if _in_the_way(current, before):
                return _name_taken()
            writing.move(current, before, across)
        return "undone", ""
    if record["state"] == "written" and whole not in (detail.get("sha_after"), None):
        return "left", f"{current.name} changed since it was written, so it was left as it is."
    if current != before:
        if _in_the_way(current, before):
            return _name_taken()
        writing.move(current, before, across)
    head, tail = _ends(record, images)
    restored = writing.rebuild(before, head, tail, detail["digest"], detail.get("odd"))
    if restored.sha256 != detail["sha_before"]:
        return "undone", (
            f"{before.name} has its old tags and its sound again, but isn’t the same byte for"
            " byte: it was damaged before the curator wrote to it."
        )
    return "undone", ""


def _as_before(path: Path, detail: Mapping[str, Any]) -> bool:
    """Whether a file is what a record says it was before its tags were written."""
    if kept := detail.get("in_place"):
        return in_place.state_of(path, kept) == "before"
    return bool(_sha(path) == detail["sha_before"])


def _ends(record: Mapping[str, Any], images: Mapping[str, bytes]) -> tuple[bytes, bytes]:
    """What came before a file's audio and after it, as its record keeps them."""
    packed = writing.Packed(
        record["head"] or b"",
        record["tail"] or b"",
        record["pages"] or b"",
        [(str(c[0]), int(c[1]), int(c[2]), str(c[3])) for c in record["detail"].get("cuts", [])],
    )
    return writing.unpack(packed, images)


def _undo_in_place(
    record: dict[str, Any],
    before: Path,
    current: Path,
    images: Mapping[str, bytes],
    starting: Callable[[int], None],
    across: Callable[[], None],
) -> tuple[str, str]:
    """Tags written into the file itself (0106), put back there; one that got another name on
    the disk since is copied and swapped in, so that the other keeps what it has."""
    if current != before and _in_the_way(current, before):
        return _name_taken()
    head, tail = _ends(record, images)
    sure = record["state"] == "written"
    kept = record["detail"]["in_place"]
    state = in_place.state_of(current, kept)
    if sure and state not in ("before", "after"):
        return "left", f"{current.name} changed since it was written, so it was left as it is."
    if sure and state == "after" and current.stat().st_nlink > 1:
        now = writing.examine(current)
        odd = writing.odd_pages(current, now.layout, head)
        writing.rebuild(current, head, tail, now.digest, odd.get("odd"))
    elif state != "before":
        starting(record["id"])
        if in_place.put_back(current, kept, head, tail) == "changed":
            return "left", f"{current.name} changed since it was written, so it was left as it is."
    if current != before:
        writing.move(current, before, across)
    return "undone", ""


def _taken_out(
    params: Mapping[str, Any], slots: SlotClient, roots: undoing.Roots
) -> dict[str, Any]:
    """An undo unit of an album that later jobs wrote to as well: this job's change alone
    goes (replay.py)."""
    from . import replay

    given = params["records"], params["later"], params["images"]
    if why := params.get("stopped"):
        # Of files that later jobs wrote to, only those its own records say are done with.
        each = [(r, bool(r["detail"].get("done"))) for r in params["records"]]
        done = replay.Outcome(
            results=[
                {"id": r["id"], "outcome": "undone" if back else AGAIN}
                | {"note": "" if back or r["action"] == "folder" else why}
                | ({"folder": True} if r["action"] == "folder" else {})
                for r, back in each
            ]
        )
    else:
        done = replay.taken_out(*given, slots.call, roots)
    root = Path(params["root"])
    # Where some of it couldn't go, the album is still where that is, and some of it at home.
    stays = any(r["outcome"] != "undone" for r in done.results) and _has_audio(root / params["now"])
    to = params["now"] if stays else params["home"]
    folder = root / to
    tops = dict.fromkeys([folder, root / params["home"]])
    inside = sorted(p for top in tops for p in top.rglob("*") if p.is_dir())
    return {
        "results": done.results,
        **({"kept": done.kept} if done.kept else {}),
        "home": params["home"],
        "to": to,
        "before": params["before"],
        # An album of disc folders: each of them.
        "read": [
            {"folder": p.relative_to(root).as_posix(), "files": files}
            for p in dict.fromkeys([*inside, *tops])
            if p != folder and p.is_dir() and (files := _audio(p))
        ],
        "files": _audio(folder) if folder.is_dir() else [],
        "names": sorted(os.listdir(folder)) if folder.is_dir() else [],
    }


def _stays(subject: str, params: Mapping[str, Any], roots: undoing.Roots) -> str:
    """Why an album isn't put back now, in words; '' where it can be. Nothing of it is touched
    then, and it can still be undone."""
    records = params["records"]
    now: Callable[[dict[str, Any]], str] = undoing.where_now
    if params.get("later") and (params.get("look") or params.get("home_root")):
        from . import replay

        now = replay.now_of(records, params["later"])
    # One that is back already isn't looked for where it was: with the last album out of it, that
    # library is rightly empty. Nor, before what came later is undone, where that took it from.
    looked: list[str] = []
    for record in records:
        before = record["path_before"]
        if params.get("look"):
            looked += [now(record)] if record["action"] != "folder" else []
        else:
            looked += [before] if before and os.path.lexists(before) else _paths(record)
    if away := roots.away(*map(Path, looked)):
        return (
            f"{away}. Is its disk or share connected? Nothing was put back. Once it is, Undo "
            "works again."
        )
    if not params.get("home_root"):
        return ""
    home = Path(params["home_root"]) / subject
    way = undoing.in_the_way(records, home, params.get("stayed"), params.get("back") or (), now)
    return undoing.taken(way, subject) if way is not None else ""


def _landed(records: list[dict[str, Any]]) -> list[str]:
    """The folders music went to that wasn't in them, moved or copied."""
    landed = (
        os.path.dirname(r["path_after"])
        for r in records
        if r["action"] in ("move", "tags", "copy")
        and r["path_after"]
        and undoing.is_music(Path(r["path_after"]))
        and os.path.dirname(r["path_before"] or "") != os.path.dirname(r["path_after"])
    )
    return list(dict.fromkeys(landed))


def _looked(subject: str, params: Mapping[str, Any]) -> dict[str, Any]:
    """Whether an album can go back once what was written to it later is undone, told before any
    of that is: not where its copy is the only one left, or another album has its old folder."""
    if why := _stays(subject, params, undoing.Roots(params.get("roots") or ())):
        return {"results": [], "stays": why}
    if params.get("copied"):
        from . import replay

        records, again = replay.beneath(params["records"], params.get("later") or [])
        why = undoing.only_copy(records, params["copied"], undoing.Read(), again)
        if why and undoing.copies(records):
            return {"results": [], "stays": why, "only_copy": True}
    return {"results": [], "looked": True}


def undo_album(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """An undo unit: put one album back as its records say, and read it again; and the
    folder it was put together with, which keeps its own files (Phase 12). look: nothing is
    touched, and it says only whether the album could go back. stopped: it was given up on half
    way, and why: what of it is back is told, and no more is put back."""
    if params.get("look"):
        return _looked(subject, params)
    with _back_in_turn(subject, params, slots):
        kept = (params.get("left_empty") or {}).items()
        away = {folder: was for folder, was in kept if not os.path.isdir(folder)}
        out = _undone(subject, params, slots)
        for folder, was in away.items():
            if os.path.isdir(folder):
                rights_again(Path(folder), was)
        return out


def _undone(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    roots = undoing.Roots(params.get("roots") or ())
    read = undoing.Read()
    stopped = str(params.get("stopped") or "")
    if stopped:
        _hidden_gone([*params["records"], *(params.get("later") or ())])
    elif why := _stays(subject, params, roots):
        return {"results": [], "stays": why}
    originals = None
    if params.get("copied") and not stopped:
        why, originals = undoing.originals(params["records"], params["copied"], read)
        if why and undoing.copies(params["records"]):
            return {"results": [], "stays": why, "only_copy": True}
    if params.get("later"):
        return _taken_out(params, slots, roots)
    records = params["records"]
    if params.get("cut_off"):
        # Or its new folder would stay for them.
        _half_made_gone(records, params.get("making"))
    elif not stopped:
        # As a job left them that was given up on half way.
        _hidden_gone(records)
        if params.get("copied"):
            _unfinished_gone(records, params["copied"])
    # A copy the user deleted, or moved by hand, counts as gone; and it is said.
    copied = undoing.copies(records)
    missing = bool(copied) and not any(
        os.path.lexists(r["path_after"]) or r["detail"].get("going") for r in copied
    )
    deleted: list[str] = []
    if stopped:
        results = _as_far(records, roots, stopped)
    else:
        results = undo_records(
            records,
            params["images"],
            _starting(slots),
            roots,
            _marking(slots),
            read.sha,
            _across(slots),
            originals,
            _going(slots),
            params.get("curators"),
            params.get("took") or (),
            deleted,
            partial(_weighed, read, params.get("wrote") or {}) if originals is not None else None,
        )
    out: dict[str, Any] = {
        "results": results,
        **({"missing": True} if missing else {}),
    }
    if deleted:
        out["curators_went"] = deleted  # not merely in a folder that has another name again
    if away := [f for f in params.get("curators") or {} if not os.path.isdir(f)]:
        out["curators_gone"] = sorted(away)
    if params.get("root") and params.get("read") is not None:
        # Use, or an edit renaming nothing (decision 0079): the folders it wrote in.
        root = Path(params["root"])
        out["read"] = [
            {"folder": f, "files": _audio(root / f) if (root / f).is_dir() else []}
            for f in params["read"]
        ]
    if params.get("others") is not None:
        # The folders loose tracks went to (decision 0097), and what is in them now.
        out["others"] = [
            {
                **other,
                "files": _audio(where) if where.is_dir() else [],
                "names": sorted(os.listdir(where)) if where.is_dir() else [],
            }
            for other in params["others"]
            for where in [Path(other["root"]) / other["folder"]]
        ]
    elif landed := _landed(records):
        # Every folder its music went to: a second album's of the same folder, or its discs'.
        out["went"] = [
            {"at": at, "files": _audio(Path(at)) if Path(at).is_dir() else []} for at in landed
        ]
    if params.get("written_to") and any(r["outcome"] == AGAIN for r in results):
        # What of it is still where it was written to, until the next try.
        where = Path(params["written_to"])
        if where != Path(params.get("root") or "/") / subject and where.is_dir():
            out["there"] = {"files": _audio(where), "names": sorted(os.listdir(where))}
    if params.get("root"):
        folder = Path(params["root"]) / subject
        out["files"] = _audio(folder) if folder.is_dir() else []
        out["names"] = sorted(os.listdir(folder)) if folder.is_dir() else []
        # Every other folder its music went back to: its discs', another album's.
        went = {Path(r["path_before"]).parent for r in records if undoing.goes_back(r)}
        out["back"] = [
            {
                "folder": _folder_of(Path(params["root"]), at),
                "files": _audio(at),
                "names": sorted(os.listdir(at)),
            }
            for at in sorted(went - {folder})
            if at.is_dir() and Path(params["root"]) in (at, *at.parents)
        ]
        if params.get("also") is not None:
            other = Path(params["root"]) / params["also"]
            out["also_files"] = _audio(other) if other.is_dir() else []
            out["also_names"] = sorted(os.listdir(other)) if other.is_dir() else []
    return out
