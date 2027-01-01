# SPDX-License-Identifier: GPL-3.0-or-later
"""What an Undo looks at before it touches a file (the review of release candidate 31): whether
the libraries' folders are there, whether a copy it is to delete is the only one left, and
whether another album has the folder this one goes back to."""

from __future__ import annotations

import contextlib
import errno
import hashlib
import mmap
import os
import stat
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from mediafile import MediaFile

from . import in_place, plays, writing
from .away import away, says
from .listing import AUDIO, left_out

Record = dict[str, Any]


def respelt(record: Mapping[str, Any]) -> bool:
    """Whether a record is of a folder given other capitals, on a disk that doesn't tell them
    apart: no file went anywhere."""
    before, after = record["path_before"], record["path_after"]
    return bool(record["action"] == "folder" and before and after and before != after)


def is_music(path: Path) -> bool:
    return path.suffix.lower() in AUDIO and not left_out(path.name)


def sha_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(writing.CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def same_as(path: Path, sha256: str) -> bool:
    """Whether a path is a plain file with this content."""
    return path.is_file() and not path.is_symlink() and sha_of(path) == sha256


def one_file(one: Path, other: Path) -> bool:
    """Whether two paths lead to one and the same file, by a link or another mount. A second
    name on the disk (a hard link) is a file of its own: the other keeps what it has."""
    if not os.path.samefile(one, other):
        return False
    linked = one.is_symlink() or other.is_symlink()
    return linked or one.stat().st_nlink < 2 or writing.itself(one, other)


def twice(one: Path, other: Path) -> bool:
    """Whether a file is there under both paths, as after a move between two disks that was cut
    off: copied already, and the old one not yet gone."""
    return (
        one.is_file()
        and other.is_file()
        and not one_file(one, other)
        and one.stat().st_size == other.stat().st_size
        and sha_of(one) == sha_of(other)
    )


class Roots:
    """The libraries' folders an album's files are in: a file that isn't there was deleted
    only where its library's folder is. given: each folder, and whether it had albums."""

    def __init__(self, given: Iterable[Sequence[Any]] = ()) -> None:
        self.given = [(Path(str(root)), bool(had)) for root, had in given]

    def away(self, *paths: Path | None) -> str:
        """Why these can't be told from files that were deleted, in words; '' where they can."""
        for root, had in dict.fromkeys(each for p in paths if p for each in self._of(p)):
            if why := away(root, had):
                return says(why).split(". ")[0]
        return ""

    def _of(self, path: Path) -> list[tuple[Path, bool]]:
        """The innermost of the folders a file is in, if it is in one."""
        roots = [(r, had) for r, had in self.given if r == path or r in path.parents]
        return sorted(roots, key=lambda each: len(each[0].parts))[-1:]


# ── A copy, and what it is a copy of ─────────────────────────────────────────────


def copies(records: Iterable[Record]) -> list[Record]:
    """The records of music files copied."""
    return [
        r
        for r in records
        if r["action"] == "copy" and r["path_after"] and is_music(Path(r["path_after"]))
    ]


def _of_the_disk(error: BaseException) -> OSError | None:
    """The disk's own error, where mutagen says of it that a file can't be read."""
    said: BaseException | None = error
    while said is not None and not isinstance(said, OSError):
        said = said.__cause__ or said.__context__
    # EINVAL is a place looked for in a damaged file that isn't there, not the disk.
    return said if said is not None and said.errno not in (None, errno.EINVAL) else None


def _quickly(path: Path) -> tuple[Any, ...]:
    """What tells most music files apart, from a few reads: how much audio it has, and its
    first and last bytes. Ogg's pages are numbered, so only how much."""
    try:
        where = writing.layout(path)
    except OSError:
        raise
    except Exception as error:  # not one the curator can take apart, as in quarantine
        if (said := _of_the_disk(error)) is not None:
            raise said from error
        return ("whole", path.stat().st_size)
    if where.ogg:
        return ("ogg", where.end - where.start)
    fd = os.open(path, os.O_RDONLY)
    try:
        return (where.end - where.start, in_place.audio_sum(fd, where.start, where.end))
    finally:
        os.close(fd)


def begun_of(hidden: Path, original: Path) -> bool:
    """Whether a file that a stop left is a copy of this one, all of it or as far as it got."""
    try:
        if 0 < original.stat().st_size >= hidden.stat().st_size and _begins(hidden, original):
            return True
        if not is_music(original) or _quickly(hidden) != _quickly(original):
            return False
        read = Read()
        return read.music(hidden) == read.music(original)
    except OSError:
        return False


def went_bad(copy: Path, original: Path, read: Read) -> bool:
    """Whether a copy whose music isn't its original's any more is shown to be damaged: it can't
    be taken apart, or doesn't play from beginning to end, and what is left of it is that one's.
    Any other is the user's, such as a better recording put in its place; a damaged one of the
    user's own, too, may be the only one there is."""
    wrong = plays.wrong_with(copy)
    if wrong is not None and wrong["kind"] == "open":
        read.music(copy)  # the disk's own errors are raised
        return True  # nothing can be heard of it
    apart = read.music(copy)[0] == "audio" or read.music(original)[0] != "audio"
    return (wrong is not None or not apart) and _mostly(copy, original)


# How many places of a file are looked for in another, and how much is read of each.
PLACES, PLACE = 64, 64


def _mostly(copy: Path, original: Path) -> bool:
    """Whether most of the music a file holds is its original's, wherever in it that begins: by
    some places of that one's. Silence says nothing, as it may be in any."""
    begins, ends = 0, original.stat().st_size
    with contextlib.suppress(writing.Unsupported):
        where = writing.layout(original)
        begins, ends = where.start, where.end
    if ends - begins < PLACE or not copy.stat().st_size:
        return False
    with original.open("rb") as f:
        samples = []
        for n in range(PLACES):
            at = (ends - begins - PLACE) * n // (PLACES - 1)
            f.seek(begins + at)
            samples.append((at + PLACE, f.read(PLACE)))
    with copy.open("rb") as g, mmap.mmap(g.fileno(), 0, access=mmap.ACCESS_READ) as held:
        # One that stops early has only the first of them.
        due = [s for at, s in samples if at <= len(held) and len(set(s)) >= PLACE // 4]
        return bool(due) and 2 * sum(held.find(s) >= 0 for s in due) > len(due)


def _begins(one: Path, other: Path) -> bool:
    """Whether a file is the beginning of another, or the same."""
    with one.open("rb") as f, other.open("rb") as g:
        while chunk := f.read(writing.CHUNK):
            if chunk != g.read(len(chunk)):
                return False
    return True


def mark_of(path: Path) -> tuple[int, ...]:
    """What tells whether a file was written to meanwhile."""
    there = path.stat()
    return there.st_ino, there.st_size, there.st_mtime_ns, there.st_ctime_ns


class Read:
    """The files read whole, so that none is read twice, as long as nobody writes to it."""

    def __init__(self) -> None:
        self._sums: dict[str, tuple[tuple[int, ...], str]] = {}
        self._music: dict[str, tuple[tuple[int, ...], tuple[str, str]]] = {}

    def sha(self, path: Path) -> str:
        mark, kept = mark_of(path), self._sums.get(str(path))
        if kept is None or kept[0] != mark:
            kept = self._sums[str(path)] = (mark, sha_of(path))
        return kept[1]

    def music(self, path: Path) -> tuple[str, str]:
        """All of a file's audio; or all of the file, where the curator can't tell its audio."""
        mark, kept = mark_of(path), self._music.get(str(path))
        if kept is None or kept[0] != mark:
            kept = self._music[str(path)] = (mark, self._heard(path, mark))
        return kept[1]

    def _heard(self, path: Path, mark: tuple[int, ...]) -> tuple[str, str]:
        try:
            found = writing.examine(path)
        except OSError:
            raise
        except Exception as error:
            if (said := _of_the_disk(error)) is not None:
                raise said from error
            return "file", self.sha(path)
        self._sums[str(path)] = (mark, found.sha256)
        return "audio", found.digest


class _Originals:
    """The files an album's copy may be of: those its records name, and what else is in the
    folder it was copied from, where one may have another name since. Each is read once."""

    def __init__(
        self,
        copied: Mapping[str, Any],
        read: Read | None,
        again: Mapping[str, Sequence[Record]] | None = None,
    ) -> None:
        self.root, self.read, self.again = Path(copied["root"]), read, again or {}
        self.folders = [self.root / f for f in dict.fromkeys(copied["folders"])]
        self._quick: dict[tuple[Any, ...], list[Path]] | None = None
        self._sizes: dict[Path, dict[int, list[Path]]] = {}
        # The music that is some copy's already: two tracks may sound the same.
        self._taken: set[Path] = set()
        # What the disk said of one that couldn't be read.
        self.error: OSError | None = None
        # Copies whose original is there, but is not what it was when they were copied.
        self.unproven: set[str] = set()

    def of(self, record: Record) -> Path | None:
        """The original of a copy, if it is there with the same music; or, of what isn't music,
        the same byte for byte. The copy has other tags, so the music is compared."""
        copy, named = Path(record["path_after"]), record["detail"].get("of")
        if not is_music(copy):
            return self._same(record, copy, named)
        quick = _quickly(copy)
        first = Path(named) if named else None
        if first is not None and self._first_look(first) == quick and self._is_of(copy, first):
            self._taken.add(first)
            return first
        if self._quick is None:
            self._quick = {}
            for each in self._music():
                self._quick.setdefault(self._first_look(each), []).append(each)
        found = next((o for o in self._quick.get(quick, []) if self._is_of(copy, o)), None)
        if found is None and first is not None:
            found = self._as_copied_from(record, copy, first)
        self._taken |= {found} if found is not None else set()
        return found

    def _as_copied_from(self, record: Record, copy: Path, first: Path) -> Path | None:
        """The original the record names, for a copy whose music isn't what it was (it went bad,
        or a write changed its audio): where the original is what it was as it was copied, by
        the audio's mark or the whole file's that the record kept. A copy that no longer
        matches anything stays, and is said to (unproven)."""
        if first in self._taken or not self._may_be(copy, first):
            return None
        detail, read = record["detail"], self.read or Read()
        try:
            if digest := detail.get("digest"):
                found = read.music(first) == ("audio", digest)
                as_copied = read.music(copy) == ("audio", digest)
            elif sha := detail.get("sha_after"):
                found = read.sha(first) == sha
                as_copied = read.sha(copy) == sha
            else:
                return None
        except OSError as error:
            self.error = error
            return None
        if not found and not as_copied:
            self.unproven.add(str(record["path_after"]))
        return first if found else None

    def _may_be(self, copy: Path, original: Path) -> bool:
        return original.is_file() and not original.is_symlink() and not one_file(copy, original)

    def _first_look(self, path: Path) -> tuple[Any, ...]:
        try:
            return _quickly(path) if stat.S_ISREG(path.stat().st_mode) else ("no file",)
        except FileNotFoundError, NotADirectoryError:
            return ("gone",)
        except OSError as error:
            self.error = error
            return ("unread",)

    def _is_of(self, copy: Path, original: Path) -> bool:
        """Whether two files that look alike are two, with the same music."""
        if original in self._taken or not self._may_be(copy, original):
            return False
        if self.read is None:
            return True
        mine = self.read.music(copy)
        try:
            return mine == self.read.music(original)
        except OSError as error:
            self.error = error
            return False

    def _music(self) -> list[Path]:
        return [
            folder / name
            for folder in self.folders
            if folder.is_dir()
            for name in sorted(os.listdir(folder))
            if is_music(Path(name))
        ]

    def _same(self, record: Record, copy: Path, named: str | None) -> Path | None:
        kept = record["detail"].get("sha_after")
        beside = bool(record["detail"].get("of_the_artist"))
        if again := self.again.get(str(copy)):
            # Written into since by the same write, such as a list whose names were corrected:
            # what is looked for is the file as it was copied.
            last = again[-1]
            left = last["detail"].get("sha_after") if last["state"] == "written" else None
            was = str(kept or again[0]["detail"]["replaced"])
            if left and not _kept_by_undo(again) and sha_of(copy) not in (left, was):
                return copy  # changed since, as below; not where it was put back as it had been
            return self._as_copied(was, named, beside)
        there = copy.stat().st_size
        for original in [*([Path(named)] if named else []), *self._others(beside).get(there, [])]:
            if not self._may_be(copy, original) or original.stat().st_size != there:
                continue
            try:
                if self.read is None or self.read.sha(original) == (kept or self.read.sha(copy)):
                    return original
            except OSError as error:
                self.error = error
        # Changed since it was copied, it stays whatever becomes of the rest (_copy_gone).
        return copy if kept and sha_of(copy) != kept else None

    def _as_copied(self, sha: str, named: str | None, beside: bool) -> Path | None:
        """The file with this content, whatever its size."""
        others = [p for paths in self._others(beside).values() for p in paths if not is_music(p)]
        for original in [*([Path(named)] if named else []), *others]:
            try:
                if original.is_file() and not original.is_symlink() and sha_of(original) == sha:
                    return original
            except OSError as error:
                self.error = error
        return None

    def _missed(self, error: OSError) -> None:
        if not isinstance(error, (FileNotFoundError, NotADirectoryError)):
            self.error = error

    def _others(self, beside: bool) -> dict[int, list[Path]]:
        """The files of the old folder, by their size: also those in folders inside it, such as
        scans; or (beside) those of the artist's folder it is in. Of the library's own folder,
        only what lies in it."""
        inside = [self.root / self.folders[0].relative_to(self.root).parent] if beside else []
        found: dict[int, list[Path]] = {}
        for folder in inside or self.folders:
            if folder not in self._sizes:
                sizes: dict[int, list[Path]] = {}
                for at, inner, names in os.walk(folder, onerror=self._missed):
                    if beside or folder == self.root:
                        inner.clear()
                    for path in (Path(at) / name for name in sorted(names)):
                        with contextlib.suppress(OSError):
                            if path.is_file():
                                sizes.setdefault(path.stat().st_size, []).append(path)
                self._sizes[folder] = sizes
            for size, paths in self._sizes[folder].items():
                found.setdefault(size, []).extend(paths)
        return found


def _alone(record: Record, mine: Sequence[Record]) -> bool:
    """Whether a file of the artist's, copied with an album, goes with it: no other album of
    the artist's is there."""
    ours = {str(r["path_after"]) for r in mine}
    around = Path(record["path_after"]).parent
    return not any(is_music(p) and str(p) not in ours for p in around.rglob("*"))


def _rewritten(records: Iterable[Record]) -> dict[str, list[Record]]:
    """What the same write replaced, or took away for a cover of the other format, of each of
    the files it had copied."""
    out: dict[str, list[Record]] = {}
    for record in sorted(records, key=lambda r: int(r["id"])):
        if record["action"] in ("cover", "file") and record["detail"].get("replaced"):
            out.setdefault(str(record["path_before"]), []).append(record)
    return out


def _only_here(
    without: Sequence[Record], music: Collection[str], folder: Path, kept: bool = False
) -> str:
    """That files copied with an album, such as its booklet, have no original any more, and
    what the user can do. kept: they aren't in the library either (_kept_by_undo)."""
    names = []
    for record in sorted(without, key=lambda r: str(r["path_after"])):
        path = Path(record["path_after"])
        apart = str(path.parent) not in music and not record["detail"].get("of_the_artist")
        names.append(f"{path.parent.name}/{path.name}" if apart else path.name)
    if len(names) > 3:
        listed = f"{', '.join(names[:2])} and {len(names) - 2} more files"
    else:
        listed = " and ".join([*([", ".join(names[:-1])] if names[1:] else []), names[-1]])
    where = folder
    if all(r["detail"].get("of_the_artist") for r in without):
        of = without[0]["detail"].get("of")
        where = Path(of).parent if of else folder.parent
    if len(names) == 1:
        is_, was, one, it = "is", "it was", "one", "it"
    else:
        is_, was, one, it = "are", "they were", "ones", "them"
    if kept:
        return (
            f"{listed} {is_} no longer in {where} as {was} copied, and only the records of Undo "
            f"have {it} still. The copy stays. Put {it} back there, and Undo works again."
        )
    return (
        f"{listed} {is_} no longer in {where} as {was} copied, so the {one} in the library may "
        f"be the only {one}. The copy stays. Put {it} back there, or move {it} out of the copy, "
        "and Undo works again."
    )


def _kept_by_undo(records: Sequence[Record] | None) -> bool:
    """Whether a file a write had copied is no longer in the copy, whatever is there: a cover it
    then replaced. A list is, with other names in it."""
    return any(r["action"] == "cover" for r in records or ())


def only_copy(
    records: Sequence[Record],
    copied: Mapping[str, Any],
    read: Read | None = None,
    again: Mapping[str, Sequence[Record]] | None = None,
) -> str:
    """Why the copies these records made stay, or '' (originals)."""
    return originals(records, copied, read, again)[0]


def originals(
    records: Sequence[Record],
    copied: Mapping[str, Any],
    read: Read | None = None,
    again: Mapping[str, Sequence[Record]] | None = None,
) -> tuple[str, dict[str, Path]]:
    """Where the original of each copy these records made is; or why the copies stay, as one
    of them isn't there any more: all of them, so that no folder is left with a booklet that
    no album is listed for. copied: the library they came from (root, and whether it had
    albums), the album's folder in it, and the folders its files were in. read: reads the
    files whole, as before one is deleted; without it a few reads of each tell, as before a
    click is answered. again: what was written since in place of a file they copied, by its
    path, where later writes are to go first (replay.beneath); else by the same write."""
    again = _rewritten(records) if again is None else again
    mine = [
        r
        for r in records
        if r["action"] == "copy"
        and r["path_after"]
        and (os.path.lexists(r["path_after"]) or _kept_by_undo(again.get(r["path_after"])))
    ]
    if not mine:
        return "", {}
    root, folder = Path(copied["root"]), str(copied["folder"])
    if away(root, bool(copied["had"])):
        return (
            f"{root} isn’t there now, so the curator can’t tell whether the original is still "
            "in it. The copy stays."
        ), {}
    look, found = _Originals(copied, read, again), dict[str, Path]()
    without: list[Record] = []
    # The music first: it is what is said, where that is gone.
    for record in sorted(mine, key=lambda r: not is_music(Path(r["path_after"]))):
        try:
            original = look.of(record)
        except OSError as error:
            look.error, original = error, None
        if original is not None:
            found[record["path_after"]] = original
        elif look.error is not None:
            why = look.error.strerror or type(look.error).__name__
            name = Path(record["path_after"]).name
            return (
                f"the original of {name} couldn’t be compared with it ({why}). The copy stays.",
                {},
            )
        elif is_music(Path(record["path_after"])):
            if str(record["path_after"]) in look.unproven:
                name = Path(record["path_after"]).name
                return (
                    f"{name} is not as it was copied, and its original in {root / folder} is not "
                    "as it was either, so this copy is the only good one. It stays."
                ), {}
            return (
                f"its original isn’t in {root / folder} any more, so this copy is the only one. "
                "It stays."
            ), {}
        elif not record["detail"].get("of_the_artist") or _alone(record, mine):
            without.append(record)
    if not without:
        return "", found
    music = {os.path.dirname(r["path_after"]) for r in mine if is_music(Path(r["path_after"]))}
    kept = all(_kept_by_undo(again.get(r["path_after"])) for r in without)
    return _only_here(without, music, root / folder, kept), {}


# ── The folder an album goes back to ─────────────────────────────────────────────


def where_now(record: Record) -> str:
    """Where a record left its file."""
    return str(record["path_after"] or record["detail"].get("to"))


def goes_back(record: Record) -> bool:
    """Whether a record moved a music file out of its folder."""
    before, after = record["path_before"], record["path_after"] or record["detail"].get("to")
    return bool(
        record["action"] in ("move", "tags")
        and before
        and after
        and is_music(Path(before))
        and os.path.dirname(before) != os.path.dirname(after)
    )


def in_the_way(
    records: Sequence[Record],
    home: Path,
    stayed: Collection[str] | None,
    back: Collection[str] = (),
    now: Callable[[Record], str] = where_now,
    leave: Collection[str] = (),
) -> Path | None:
    """A music file of another album in the folder this one goes back to, if there is one.
    home: that folder; stayed: the music files that were left in it, by their names from there,
    as those on no track of the album are; None where that wasn't kept, before the review of
    release candidate 31: then only a folder that was left empty can be told. back: files put
    back there by an Undo that got only so far. now: where a record's file is. leave: files that
    are gone from there by then."""
    moved = {str(r["path_before"]): (now(r), r) for r in records if goes_back(r)}
    emptied = {
        str(r["path_before"])
        for r in records
        if r["action"] == "folder" and not r["detail"].get("made") and not respelt(r)
    }
    where = {now(r) for r in records if r["action"] != "folder"}
    ours: set[tuple[int, int]] = set()  # by what they are, told of last, as it asks the disk

    def is_ours(path: Path) -> bool:
        """One of its own under a name in other capitals, on a disk that doesn't tell them
        apart."""
        for each in where if not ours else ():
            with contextlib.suppress(OSError):
                there = os.stat(each)
                ours.add((there.st_dev, there.st_ino))
        there = path.stat()
        return (there.st_dev, there.st_ino) in ours

    # Put there before a stop, and not told yet (replay.py).
    where |= {str((r["detail"].get("next") or {}).get("at")) for r in records}
    for folder in dict.fromkeys(os.path.dirname(p) for p in moved):
        at = Path(folder)
        if not (at == home or home in at.parents) or not at.is_dir():
            continue
        for name in sorted(os.listdir(at)):
            path = at / name
            if str(path) in leave or not is_music(path) or not path.is_file():
                continue
            if str(path) in moved:
                mine, record = moved[str(path)]
                # It never left, or is back; or it was on its way between two disks.
                if record["state"] == "kept" or mine == str(path) or not os.path.lexists(mine):
                    continue
                half = record["detail"].get("across") and twice(Path(mine), path)
                if not half and not is_ours(path):
                    return path
                continue
            if str(path) in where or str(path) in back:
                continue
            known = path.relative_to(home).as_posix() in stayed if stayed is not None else None
            another = known is False or (known is None and folder in emptied)
            if another and not is_ours(path) and _plays(path):
                return path
    return None


def _plays(path: Path) -> bool:
    """Whether a file can be read as music: one that can't is no album, as when it is back
    from quarantine alone."""
    try:
        MediaFile(str(path))
    except OSError:
        raise
    except Exception:
        return False
    return True


def taken(path: Path, folder: str) -> str:
    """That another album has the folder, and which."""
    named = ""
    try:
        media = MediaFile(str(path))
        album, artist = media.album, media.albumartist or media.artist
        named = f": “{album}”" + (f" by {artist}" if artist else "") if album else ""
    except Exception:  # not one that says
        named = ""
    there = f"its old folder, {folder}," if folder else "the library’s own folder, where it was,"
    return (
        f"{there} holds another album now{named}. Nothing was put back. Once that album is "
        "somewhere else, Undo works again."
    )
