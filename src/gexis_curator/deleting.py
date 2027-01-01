# SPDX-License-Identifier: GPL-3.0-or-later
"""Deleting one copy of a release the library holds more than once, in a worker (decision
0087). It is the only thing the curator does that can't be undone, so:

- What goes is a plan the service made and the user was shown (duplicates.py): every file,
  with its size and time. Nothing else is ever deleted, and a folder only when it is empty.
- Just before, everything is looked at again: the copy kept is there, is another folder on
  the disk, and each of its audio files is read to its end; neither copy has changed.
- Files are reached one folder at a time from the library's own folder, never through a
  link, and a link is removed as a link.
- What only this copy has goes into the copy kept first: copied, checked, and never over a
  file there. If that fails, nothing of this copy is deleted.
- A folder inside it that holds other music is left alone, whole.

Before the first file goes, the service is told ('deleting.note'). After a stop half-way,
the same plan is finished: the files it names, if they are still as they were shown.
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import os
import secrets
import stat
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from mediafile import MediaFile

from . import writing
from .listing import AUDIO, left_out
from .scan import read_file
from .slots import SlotClient

# Audio the curator doesn't read: it can't say what a copy holding any would lose.
UNREAD = frozenset(
    {
        ".aa3", ".ac3", ".amr", ".au", ".caf", ".dff", ".dts", ".iso", ".m4b", ".mka", ".mp1",
        ".mp2", ".mpa", ".ofr", ".ra", ".shn", ".spx", ".tak", ".tta",
    }
)  # fmt: skip
MUSIC = AUDIO | UNREAD
# A file made in one folder to see whether it shows in the other: the same place twice.
PROBE = ".curator-check-"

_FOLDER = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
_FILE = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC


class Refused(Exception):
    """This copy isn't deleted, and why, without a file's or a folder's name (it is logged)."""


GONE = "its folder isn’t there any more. Check the library again."
CHANGED = "its files changed since they were shown. Check the library, then look at them again."
KEPT_GONE = "the copy kept isn’t there any more, so this one is the only one left."
KEPT_CHANGED = (
    "the copy kept changed since it was shown. Check the library, then look at them again."
)
SAME_PLACE = "both folders are the same place on the disk, so deleting one would delete both."


def parts_of(folder: str) -> list[str]:
    """A folder's steps from the library's own, which is no copy's folder itself."""
    steps = folder.split("/")
    if any(s in ("", ".", "..") or "\0" in s for s in steps):
        raise Refused("it isn’t in a folder of its own.")
    return steps


def open_folder(root: Path, folder: str) -> int:
    """A folder of the library, opened one step at a time from the library's own folder,
    through no link. The caller closes it."""
    steps = parts_of(folder)
    here = os.open(root, _FOLDER)
    for step in steps:
        try:
            inner = os.open(step, _FOLDER, dir_fd=here)
        except OSError as error:
            if error.errno in (errno.ELOOP, errno.ENOTDIR):
                raise Refused("its folder is reached through a link.") from error
            raise
        finally:
            os.close(here)
        here = inner
    return here


@contextlib.contextmanager
def within(folder: int, path: str) -> Iterator[tuple[int, str]]:
    """The folder a file is in, opened from an album's, and the file's own name."""
    steps = path.split("/")
    here = os.dup(folder)
    try:
        for step in steps[:-1]:
            inner = os.open(step, _FOLDER, dir_fd=here)
            os.close(here)
            here = inner
        yield here, steps[-1]
    finally:
        os.close(here)


def _suffix(name: str) -> str:
    return PurePosixPath(name).suffix.lower()


def _listed(folder: int) -> list[tuple[str, os.stat_result]]:
    return [
        (name, os.stat(name, dir_fd=folder, follow_symlinks=False))
        for name in sorted(os.listdir(folder))
    ]


def _music_in(folder: int, device: int) -> bool:
    """Whether a folder holds any music, however deep, hidden or linked; one that can't be
    read through, or is another disk, may."""
    try:
        for name, found in _listed(folder):
            if stat.S_ISDIR(found.st_mode):
                if found.st_dev != device:
                    return True
                inner = os.open(name, _FOLDER, dir_fd=folder)
                try:
                    if _music_in(inner, device):
                        return True
                finally:
                    os.close(inner)
            elif _suffix(name) in MUSIC:
                return True
    except OSError:
        return True
    return False


@dataclass
class Survey:
    """An album's own folder as it is on the disk, its disc folders with it."""

    # Everything that is its own: path from the album's folder, size, time, and whether a link.
    files: list[dict[str, Any]] = field(default_factory=list)
    # Its folders inside, which hold no other music.
    dirs: list[str] = field(default_factory=list)
    # Folders inside that hold other music, or are another disk: never touched.
    leave: list[str] = field(default_factory=list)
    # What is neither a file, a folder nor a link.
    odd: list[str] = field(default_factory=list)
    # Files marked read-only.
    locked: list[str] = field(default_factory=list)
    # The audio the check indexes, and audio it doesn't.
    audio: list[str] = field(default_factory=list)
    unread: list[str] = field(default_factory=list)

    def shown(self) -> dict[str, Any]:
        return asdict(self)


def survey(root: Path, folder: str, pieces: Sequence[str] = ()) -> Survey:
    """What an album's folder holds; pieces: its disc folders' names (decision 0076)."""
    found = Survey()
    here = open_folder(root, folder)
    try:
        _survey(here, "", set(pieces), True, os.fstat(here).st_dev, found)
    finally:
        os.close(here)
    return found


def _survey(
    folder: int, at: str, pieces: set[str], album: bool, device: int, found: Survey
) -> None:
    for name, it in _listed(folder):
        path = at + name
        if stat.S_ISDIR(it.st_mode):
            disc = album and not at and name in pieces
            try:
                inner = os.open(name, _FOLDER, dir_fd=folder)
            except OSError:
                found.leave.append(path)
                continue
            try:
                if it.st_dev != device or not (disc or not _music_in(inner, device)):
                    found.leave.append(path)
                    continue
                found.dirs.append(path)
                _survey(inner, f"{path}/", set(), disc, device, found)
            finally:
                os.close(inner)
            continue
        if name.startswith(PROBE):
            continue  # left by a look that was cut short
        link = stat.S_ISLNK(it.st_mode)
        if not link and not stat.S_ISREG(it.st_mode):
            found.odd.append(path)
            continue
        found.files.append(
            {"path": path, "size": it.st_size, "mtime_ns": it.st_mtime_ns, "link": link}
        )
        if link:
            continue
        if not it.st_mode & 0o222:
            found.locked.append(path)
        if _suffix(name) in AUDIO and not left_out(name):
            found.audio.append(path)
        elif _suffix(name) in MUSIC:
            found.unread.append(path)


def _pour(source: int, into: int | None = None) -> tuple[str, int]:
    """A file read to its end: its SHA-256 and how many bytes came; written on, if asked."""
    digest, size = hashlib.sha256(), 0
    while chunk := os.read(source, writing.CHUNK):
        digest.update(chunk)
        size += len(chunk)
        if into is not None:
            view = memoryview(chunk)
            while view:
                view = view[os.write(into, view) :]
    return digest.hexdigest(), size


def sha_in(folder: int, path: str) -> str:
    """The SHA-256 of a file in an album's folder, through no link."""
    with within(folder, path) as (here, name):
        source = os.open(name, _FILE, dir_fd=here)
        try:
            return _pour(source)[0]
        finally:
            os.close(source)


def sha_of(path: Path) -> str:
    source = os.open(path, _FILE)
    try:
        return _pour(source)[0]
    finally:
        os.close(source)


def embedded_front(path: Path) -> bytes | None:
    """The front cover a file carries, else its first picture."""
    try:
        images = MediaFile(str(path)).images or []
    except Exception:  # a file that can't be read has no cover to give
        return None
    front = [i for i in images if i.type is not None and i.type.name == "front"]
    found = (front or images)[:1]
    return bytes(found[0].data) if found else None


# Give a file another name in the same folder or library, never over a file there.
_named = writing.named


def _why(error: OSError) -> str:
    """Why a file couldn't be deleted, after its name and a colon."""
    if error.errno in (errno.EACCES, errno.EPERM, errno.EROFS):
        return "the curator isn’t allowed to delete it"
    if error.errno in (errno.EBUSY, errno.ETXTBSY):
        return "it is in use"
    said = (error.strerror or "the disk refused").lower()
    return f"the disk answered “{said}”"


def _disk(error: OSError) -> str:
    """Why a look, or a move, came to nothing."""
    said = (error.strerror or "an error").lower()
    return f"the disk answered “{said}”, so nothing of this copy was deleted."


class _Copy:
    """One copy being deleted, by its plan."""

    def __init__(self, params: Mapping[str, Any], slots: SlotClient) -> None:
        self.plan: Mapping[str, Any] = params["plan"]
        self.root = Path(params["root"])
        self.row, self.slots = params["row"], slots
        # Where it was when the curator last stopped: "", "moving" or "deleting".
        self.phase = str(params.get("phase") or "")
        self.folder, self.keep = str(self.plan["folder"]), str(self.plan["keep"])
        self.home = self.root / self.keep
        self.here = self.kept = -1
        self.made: list[tuple[Path, str]] = []
        self.folders: list[Path] = []
        self.aside: list[tuple[Path, Path]] = []
        self.stays: dict[str, str] = {}
        self.stopped = ""

    def note(self, phase: str) -> None:
        self.slots.call("deleting.note", {"row": self.row, "phase": phase})
        self.phase = phase

    def close(self) -> None:
        for fd in (self.here, self.kept):
            if fd >= 0:
                os.close(fd)

    # ── Before anything ──────────────────────────────────────────────────────

    def look(self) -> None:
        """Every check, just before (decision 0087). Refused if any doesn't hold."""
        if self.folder == self.keep:
            raise Refused(SAME_PLACE)
        try:
            self.here = open_folder(self.root, self.folder)
        except FileNotFoundError as error:
            raise Refused(GONE) from error
        try:
            self.kept = open_folder(self.root, self.keep)
        except FileNotFoundError as error:
            raise Refused(KEPT_GONE) from error
        self._own_files()
        self._readable()
        self._kept_files()
        self._two_places()

    def _own_files(self) -> None:
        now = survey(self.root, self.folder, self.plan["pieces"])
        shown = {f["path"]: f for f in self.plan["files"]}
        found = {f["path"]: f for f in now.files}
        # Finished after a stop: files that went already are missing, and nothing is new.
        same = found.keys() <= shown.keys() if self.phase == "deleting" else found == shown
        if now.odd or not same or any(found[p] != shown[p] for p in found):
            raise Refused(CHANGED)
        if self.phase != "deleting" and now.leave != self.plan["leave"]:
            raise Refused(CHANGED)
        if self.plan["tagged"]:
            for path in now.audio:
                self._release(self.root / self.folder / path, CHANGED, unread=True)

    def _readable(self) -> None:
        """The files only this copy has were read for the plan: one that can't be now isn't
        known to be anywhere else, so nothing is deleted. Finished after a stop, those that
        went already are missing (_own_files)."""
        for path in self.plan.get("readable") or []:
            try:
                with within(self.here, path) as (inside, name):
                    os.close(os.open(name, _FILE, dir_fd=inside))
            except FileNotFoundError:
                if self.phase != "deleting":
                    raise Refused(CHANGED) from None
            except OSError as error:
                raise Refused(
                    f"{path} can’t be read now, so nothing was deleted: it isn’t known to be"
                    " anywhere else."
                ) from error

    def _release(self, path: Path, why: str, unread: bool = False) -> None:
        """Whether a file still names the release."""
        try:
            named = MediaFile(str(path)).mb_albumid
        except Exception as error:
            if unread:
                return  # one that can't be read was shown as such
            raise Refused(why) from error
        if named != self.plan["release"]:
            raise Refused(why)

    def _kept_files(self) -> None:
        """The copy kept has its files as they were shown, and each is read to its end: the
        only way to know a disk still gives it back."""
        if not self.plan["kept"]:
            raise Refused(KEPT_CHANGED)
        for one in self.plan["kept"]:
            if not self._as_shown(one):
                raise Refused(KEPT_CHANGED)
            try:
                with within(self.kept, one["path"]) as (here, name):
                    source = os.open(name, _FILE, dir_fd=here)
                    try:
                        size = _pour(source)[1]
                    finally:
                        os.close(source)
            except OSError as error:
                raise Refused(
                    "a file of the copy kept can’t be read, so this one isn’t deleted."
                ) from error
            if size != one["size"]:
                raise Refused(KEPT_CHANGED)
            if self.plan["kept_tagged"]:
                self._release(self.home / one["path"], KEPT_CHANGED)

    def _as_shown(self, one: Mapping[str, Any]) -> bool:
        """Whether a file of the copy kept is there as it was shown."""
        try:
            with within(self.kept, one["path"]) as (here, name):
                now = os.stat(name, dir_fd=here, follow_symlinks=False)
        except OSError:
            return False
        return stat.S_ISREG(now.st_mode) and (now.st_size, now.st_mtime_ns) == (
            one["size"],
            one["mtime_ns"],
        )

    def _two_places(self) -> None:
        """The two copies are two places on the disk, whatever their names: other folders,
        other files, and a file made in one doesn't show in the other."""

        def spots(folder: int, pieces: Sequence[str]) -> list[int]:
            return [os.dup(folder)] + [os.open(p, _FOLDER, dir_fd=folder) for p in pieces]

        def mark(found: os.stat_result) -> tuple[int, int]:
            return (found.st_dev, found.st_ino)

        def files(folder: int, paths: Sequence[str]) -> set[tuple[int, int]]:
            out = set()
            for path in paths:
                with contextlib.suppress(OSError), within(folder, path) as (here, name):
                    out.add(mark(os.stat(name, dir_fd=here, follow_symlinks=False)))
            return out

        there = [p for p in self.plan["pieces"] if self._still(p)]
        mine = spots(self.here, there)
        theirs = spots(self.kept, self.plan["keep_pieces"])
        try:
            if {mark(os.fstat(f)) for f in mine} & {mark(os.fstat(f)) for f in theirs}:
                raise Refused(SAME_PLACE)
            own = files(self.here, [f["path"] for f in self.plan["files"] if not f["link"]])
            if own & files(self.kept, [f["path"] for f in self.plan["kept"]]):
                raise Refused(
                    "both folders hold the same files on the disk, so deleting frees nothing."
                )
            for one in mine:
                self._probe(one, theirs)
        finally:
            for fd in (*mine, *theirs):
                os.close(fd)

    def _still(self, piece: str) -> bool:
        try:
            return stat.S_ISDIR(os.stat(piece, dir_fd=self.here, follow_symlinks=False).st_mode)
        except OSError:
            return False

    def _probe(self, one: int, others: Sequence[int]) -> None:
        for name in os.listdir(one):
            if name.startswith(PROBE):
                with contextlib.suppress(OSError):
                    os.unlink(name, dir_fd=one)
        name = PROBE + secrets.token_hex(8)
        try:
            made = os.open(
                name, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_CLOEXEC, 0o600, dir_fd=one
            )
        except OSError as error:
            raise Refused(
                "the curator isn’t allowed to change its folder, so nothing in it can be deleted."
            ) from error
        os.close(made)
        try:
            for other in others:
                with contextlib.suppress(FileNotFoundError):
                    os.stat(name, dir_fd=other, follow_symlinks=False)
                    raise Refused(SAME_PLACE)
                if name in os.listdir(other):
                    raise Refused(SAME_PLACE)
        finally:
            os.unlink(name, dir_fd=one)

    # ── What only this copy has, into the copy kept ──────────────────────────

    def move(self) -> None:
        for one in self.plan["moves"]:
            self._place(one["from"], None, one["to"], one["sha"])
        cover = self.plan["cover"]
        if cover:
            self._place(cover["from"], cover["inside"], cover["to"], cover["sha"], cover["aside"])

    def _place(
        self,
        path: str | None,
        inside: str | None,
        to: str,
        sha: str,
        aside: Sequence[Mapping[str, str]] = (),
    ) -> None:
        """One file into the copy kept: copied beside its place, checked, then given its
        name if nothing has it. Smaller covers there step aside first, under a new name."""
        target = self.home / to
        if os.path.lexists(target) and not target.is_symlink() and sha_of(target) == sha:
            # There already: copied before the curator stopped, so its own to take back.
            if self.phase == "moving":
                self.made.append((target, sha))
            return
        self._folder_for(target)
        temp = target.with_name(f".{target.name}.curator-new")
        if os.path.lexists(temp):
            temp.unlink()
        try:
            self._copy(path, inside, temp, sha)
            for one in aside:
                old, new = self.home / one["from"], self.home / one["to"]
                if not os.path.lexists(old):
                    if self.phase == "moving" and os.path.lexists(new):
                        self.aside.append((old, new))
                    continue
                _named(old, new)
                self.aside.append((old, new))
            _named(temp, target)
            self.made.append((target, sha))
        except FileExistsError as error:
            raise Refused(
                "a file with the name of one to be moved is in the copy kept now."
            ) from error
        finally:
            if os.path.lexists(temp):
                temp.unlink()
        if sha_of(target) != sha:
            raise Refused("a file didn’t arrive whole in the copy kept.")

    def _copy(self, path: str | None, inside: str | None, temp: Path, sha: str) -> None:
        into = os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_CLOEXEC, 0o600)
        times = None
        try:
            if path is not None:
                with within(self.here, path) as (here, name):
                    source = os.open(name, _FILE, dir_fd=here)
                    try:
                        found = os.fstat(source)
                        times = (found.st_atime_ns, found.st_mtime_ns)
                        came = _pour(source, into)[0]
                    finally:
                        os.close(source)
            else:
                data = embedded_front(self.root / self.folder / str(inside)) or b""
                came = hashlib.sha256(data).hexdigest()
                view = memoryview(data)
                while view:
                    view = view[os.write(into, view) :]
            os.fsync(into)
        finally:
            os.close(into)
        if came != sha:
            raise Refused(CHANGED)
        beside = self.home / self.plan["kept"][0]["path"]
        writing.like_its_neighbours(temp, beside if beside.is_file() else None)
        if times:
            os.utime(temp, ns=times)
        if sha_of(temp) != sha:
            raise Refused("a file didn’t arrive whole in the copy kept.")

    def _folder_for(self, target: Path) -> None:
        """The folders a moved file goes into, made as the ones around them; never a link."""
        inner = target.parent.relative_to(self.home).parts
        at = self.home
        for step in inner:
            at = at / step
            if not os.path.lexists(at):
                writing.make_folder(at)
                self.folders.append(at)
            elif at.is_symlink() or not at.is_dir():
                raise Refused("a folder to move files into is in the way in the copy kept.")

    def recall(self) -> None:
        """After a stop between the move and the delete: what was copied in then, to be
        taken out again, as long as this copy still has it."""
        if self.here < 0:
            return
        cover = self.plan["cover"]
        for one in (*self.plan["moves"], *([cover] if cover else [])):
            target = self.home / one["to"]
            with contextlib.suppress(OSError, Refused):
                if one["from"] is not None:
                    has = sha_in(self.here, one["from"])
                else:
                    data = embedded_front(self.root / self.folder / one["inside"]) or b""
                    has = hashlib.sha256(data).hexdigest()
                if has == one["sha"] and not target.is_symlink() and sha_of(target) == has:
                    self.made.append((target, has))
                    for old in one.get("aside") or ():
                        self.aside.append((self.home / old["from"], self.home / old["to"]))

    def take_back(self) -> None:
        """The same where the copy isn't to be deleted after all."""
        try:
            with contextlib.suppress(Refused, OSError):
                self.here = open_folder(self.root, self.folder)
                self.kept = open_folder(self.root, self.keep)
                self.recall()
                self.put_back()
        finally:
            self.close()

    def put_back(self) -> None:
        """What was moved in, taken out again: nothing of this copy was deleted."""
        for target, sha in reversed(self.made):
            with contextlib.suppress(OSError):
                if not target.is_symlink() and sha_of(target) == sha:
                    target.unlink()
        for old, new in reversed(self.aside):
            with contextlib.suppress(OSError):
                if not os.path.lexists(old):
                    _named(new, old)
        for folder in reversed(self.folders):
            with contextlib.suppress(OSError):
                folder.rmdir()

    # ── The deleting ─────────────────────────────────────────────────────────

    def delete(self) -> None:
        """The plan's files, the music last, each looked at once more; then the folders
        that are empty."""
        music = {f["path"] for f in self.plan["files"] if _suffix(f["path"]) in MUSIC}
        copied = {m["from"]: m for m in self.plan["moves"]}
        if self.plan["cover"] and self.plan["cover"]["from"]:
            copied[self.plan["cover"]["from"]] = self.plan["cover"]
        for one in sorted(self.plan["files"], key=lambda f: (f["path"] in music, f["path"])):
            path = one["path"]
            if path in music and not all(self._as_shown(k) for k in self.plan["kept"]):
                self.stopped = (
                    "the copy kept changed while this one was being deleted, so the curator "
                    "stopped."
                )
                return
            why = self._gone(one, copied.get(path))
            if why:
                self.stays[path] = why
        self._folders()

    def _gone(self, one: Mapping[str, Any], moved: Mapping[str, Any] | None) -> str:
        """Delete one file, if it is as it was shown; or why it stays."""
        try:
            with within(self.here, one["path"]) as (here, name):
                now = os.stat(name, dir_fd=here, follow_symlinks=False)
                kind = stat.S_ISLNK if one["link"] else stat.S_ISREG
                if not kind(now.st_mode) or (now.st_size, now.st_mtime_ns) != (
                    one["size"],
                    one["mtime_ns"],
                ):
                    return "it changed since it was shown"
                # Shown as staying, it stays, whatever has become of its mark since.
                if one["path"] in self.plan["locked"] or (
                    not one["link"] and not now.st_mode & 0o222
                ):
                    return "it is marked read-only"
                if moved is not None and not self._arrived(moved):
                    return "its copy in the folder kept isn’t there"
                os.unlink(name, dir_fd=here)
        except FileNotFoundError:
            return ""
        except OSError as error:
            return _why(error)
        return ""

    def _arrived(self, moved: Mapping[str, Any]) -> bool:
        target = self.home / moved["to"]
        try:
            return sha_of(target) == str(moved["sha"])
        except OSError:
            return False

    def _folders(self) -> None:
        """Its own folders, the deepest first, then the folder it was in and those above it
        up to the library's, each only if it is empty now."""
        inside = sorted(self.plan["dirs"], key=lambda d: d.count("/"), reverse=True)
        steps = parts_of(self.folder)
        above = ["/".join(steps[:n]) for n in range(len(steps), 0, -1)]
        for path in [f"{self.folder}/{d}" for d in inside]:
            self._empty(path)
        for path in above:
            if not self._empty(path):
                return

    def _empty(self, folder: str) -> bool:
        parent, _, name = folder.rpartition("/")
        try:
            at = open_folder(self.root, parent) if parent else os.open(self.root, _FOLDER)
        except OSError, Refused:
            return False
        try:
            os.rmdir(name, dir_fd=at)
        except OSError:
            return False
        finally:
            os.close(at)
        return True

    # ── What came of it ──────────────────────────────────────────────────────

    def told(self, why: str = "") -> dict[str, Any]:
        return outcome(self.root, self.plan, self.stays, why or self.stopped)


def outcome(
    root: Path, plan: Mapping[str, Any], stays: Mapping[str, str], why: str = ""
) -> dict[str, Any]:
    """What became of a copy, from what is on the disk now: the truth after a stop too."""
    try:
        left = survey(root, plan["folder"], plan["pieces"])
        there = {f["path"] for f in left.files}
        audio, gone = left.audio, False
    except OSError, Refused:
        there, audio, gone = set(), [], True
    moved = {m["from"] for m in plan["moves"]}
    if plan["cover"] and plan["cover"]["from"]:
        moved.add(plan["cover"]["from"])
    went = [f for f in plan["files"] if f["path"] not in there and f["path"] not in moved]
    here = root / plan["folder"]
    folders: dict[str, list[dict[str, Any]]] = {}
    for path in audio:
        inner = path.rpartition("/")[0]
        with contextlib.suppress(OSError):
            folders.setdefault(inner, []).append(read_file(here / path))
    kept_here = [f["path"] for f in plan["files"] if f["path"] in there]
    return {
        "state": "partly deleted" if kept_here else "deleted",
        "deleted": len(went),
        "bytes": sum(int(f["size"]) for f in went),
        "moved": [m["to"] for m in plan["moves"]] + ([plan["cover"]["to"]] if plan["cover"] else [])
        if plan["move"]
        else [],
        "stays": [
            {"file": p, "why": stays.get(p, "the curator stopped before it")} for p in kept_here
        ],
        "leave": list(plan["leave"]),
        "gone": gone,
        "reason": why if kept_here else "",
        # The audio left, for the index: by the folder inside the album's it is in.
        "left": folders,
    }


def delete_copy(_subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """A delete unit: one copy, by the plan the user confirmed."""
    if params.get("came"):
        return dict(params["came"])
    if params.get("refused"):
        why = str(params["refused"])
        if params.get("phase") == "deleting":
            # Begun before a stop, and not to be gone on with: told as it is on the disk.
            return outcome(Path(params["root"]), params["plan"], {}, why)
        if params.get("phase") == "moving":
            _Copy(params, slots).take_back()
        return {"state": "refused", "reason": why}
    copy = _Copy(params, slots)
    begun = copy.phase == "deleting"
    try:
        try:
            try:
                copy.look()
            except Refused, OSError:
                if copy.phase == "moving":
                    copy.recall()
                raise
            if not begun:
                copy.note("moving")
                copy.move()
        except (Refused, OSError) as error:
            why = str(error) if isinstance(error, Refused) else _disk(error)
            if begun:
                return copy.told(why)
            copy.put_back()
            return {"state": "refused", "reason": why}
        copy.note("deleting")
        copy.delete()
        return copy.told()
    finally:
        copy.close()
