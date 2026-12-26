# SPDX-License-Identifier: GPL-3.0-or-later
"""A library's folders as the disk lists them: which hold audio, each file's size and time,
and the folder's cover. Reads listings only. A check runs it in the library's worker, never
in the service: on a large library, or a share on spinning disks, it takes minutes, and the
screens waited for it (rc.23 findings).
"""

from __future__ import annotations

import os
from collections.abc import Collection, Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

AUDIO = frozenset(
    {
        ".mp3",
        ".flac",
        ".ogg",
        ".oga",
        ".opus",
        ".m4a",
        ".mp4",
        ".aac",
        ".wav",
        ".aif",
        ".aiff",
        ".wma",
        ".ape",
        ".wv",
        ".mpc",
        ".dsf",
    }
)
IMAGES = frozenset({".jpg", ".jpeg", ".png", ".webp", ".gif"})
# A folder's cover file, by its name without extension, as players look for it.
COVER_NAMES = ("cover", "folder", "front", "album", "albumart")


# Recycle bins and snapshots, by name, whatever its capitals: what was deleted, or is there a
# second time. Synology's, QNAP's, Windows', NetApp's, Unraid's, Samba's, macOS' and Syncthing's.
BINS = frozenset(
    {
        "#recycle",
        "#snapshot",
        "$recycle.bin",
        "@recently-snapshot",
        "@recycle",
        "~snapshot",
        ".recycle",
        ".recycle.bin",
        ".snapshot",
        ".snapshots",
        ".stversions",
        ".trash",
        ".trashes",
        ".zfs",
    }
)
# What else a system or a program keeps for itself among the user's files, and the curator does
# (unread.INSIDE): never music, and not worth telling.
_OWN = frozenset(
    {
        "@eadir",
        "@sharebin",
        "@tmp",
        "system volume information",
        ".@__thumb",
        ".@upload_cache",
        ".apdisk",
        ".appledb",
        ".appledesktop",
        ".appledouble",
        ".cache",
        ".config",
        ".directory",
        ".documentrevisions-v100",
        ".dropbox",
        ".dropbox.cache",
        ".ds_store",
        ".fseventsd",
        ".git",
        ".incomplete",
        ".local",
        ".localized",
        ".nomedia",
        ".quarantine",
        ".spotlight-v100",
        ".stfolder",
        ".streams",
        ".sync",
        ".temporaryitems",
        ".thumbnails",
        ".tmp",
        ".unwanted",
    }
)


def is_bin(name: str) -> bool:
    """Whether a folder is a recycle bin's, or holds snapshots."""
    # A disk's own bin is numbered by its user: .Trash-1000.
    return name.lower() in BINS or name.lower().startswith(".trash-")


def legible(name: str) -> bool:
    """Whether a name can be read: one written in an old character set can't, nor kept."""
    if name.isascii():
        return True
    try:
        name.encode()
    except UnicodeEncodeError:
        return False
    return True


def as_told(name: str) -> str:
    """A name with what can't be read of it as �."""
    return name.encode(errors="surrogateescape").decode(errors="replace")


def left_out(name: str) -> bool:
    """Whether a file or a folder isn't looked at at all, by its name: known ones of a system,
    of a program or the curator's own, and those whose name can't be read. One that begins with
    a dot is read as any other: some artists and albums do."""
    return (
        name.lower() in _OWN
        # Always written so, unlike an artist of that name.
        or name == "lost+found"
        or is_bin(name)
        # What macOS keeps of a file beside it, and a file on its way to its place (writing.py).
        or name.startswith("._")
        or (name.startswith(".") and ".curator-" in name)
        or not legible(name)
    )


def cover_file(names: Iterable[str]) -> str | None:
    """The folder's cover image, if it has one by a name players look for."""
    images = sorted(n for n in names if Path(n).suffix.lower() in IMAGES)
    for wanted in COVER_NAMES:
        for name in images:
            if Path(name).stem.lower() == wanted:
                return name
    return None


@dataclass(frozen=True)
class Listing:
    """One folder as a walk sees it: its audio files' size and time, and its cover file."""

    files: dict[str, tuple[int, int]]
    cover: str | None


@dataclass
class Passed:
    """What a walk had to leave out, by its path from the root: folders the disk wouldn't list,
    and those that did but wouldn't say what their files are, each with why. What is known of
    the albums there stays as it is. Also recycle bins and snapshots; and what has a name that
    can't be read, as it is told (as_told), a folder's with a / at its end."""

    shut: dict[str, str] = field(default_factory=dict)
    unsaid: dict[str, str] = field(default_factory=dict)
    bins: list[str] = field(default_factory=list)
    names: list[str] = field(default_factory=list)

    def keeps(self, folder: str) -> bool:
        """Whether a folder that wasn't found may be there all the same."""
        if folder in self.unsaid:
            return True
        while folder:
            if folder in self.shut:
                return True
            folder = folder.rpartition("/")[0]
        return False


class Unlisted(Exception):
    """A library can't be listed, or shouldn't be taken for what its folder holds now; why, as
    the screens show it."""


def _suffix(name: str) -> str:
    return os.path.splitext(name)[1].lower()


def _said(error: OSError) -> str:
    return error.strerror or type(error).__name__


def _audio(entries: Iterable[os.DirEntry[str]]) -> tuple[dict[str, tuple[int, int]], str]:
    """The audio files among a folder's entries, each asked of the disk once, and why it
    wouldn't say of some, if so; links, and those left out by their name, aren't among them."""
    files: dict[str, tuple[int, int]] = {}
    unsaid = ""
    for entry in entries:
        if _suffix(entry.name) not in AUDIO or left_out(entry.name):
            continue
        try:
            if entry.is_file(follow_symlinks=False):
                stat = entry.stat(follow_symlinks=False)
                files[entry.name] = (stat.st_size, stat.st_mtime_ns)
        except FileNotFoundError:
            continue  # gone since
        except OSError as error:
            unsaid = _said(error)
    return files, unsaid


def _entries(folder: Path) -> list[os.DirEntry[str]]:
    with os.scandir(folder) as scanned:
        return sorted(scanned, key=lambda e: e.name)


def walk(root: Path) -> dict[str, Listing]:
    """Every folder under the root that holds audio files, by its path relative to the
    root."""
    return dict(walking(root))


def walking(
    root: Path, skip: Iterable[str] = (), passed: Passed | None = None
) -> Iterator[tuple[str, Listing]]:
    """walk(), a folder at a time as it is found, but for those to skip. passed: takes what
    can't be listed; the root itself raises."""
    others = {Path(s) for s in skip}
    passed = Passed() if passed is None else passed
    waiting = [""]
    while waiting:
        relative = waiting.pop()
        try:
            entries = _entries(root / relative)
        except OSError as error:
            if not relative:
                raise
            if not isinstance(error, FileNotFoundError):
                passed.shut[relative] = _said(error)
            continue
        inside, names, files = [], [], []
        for entry in entries:
            path = f"{relative}/{entry.name}" if relative else entry.name
            try:
                folder = entry.is_dir(follow_symlinks=False)
                if not legible(entry.name):
                    passed.names.append(as_told(path) + "/" * folder)
                elif folder:
                    if is_bin(entry.name):
                        passed.bins.append(path)
                    elif not left_out(entry.name) and Path(entry.path) not in others:
                        inside.append(path)
                else:
                    names.append(entry.name)
                    files.append(entry)
            except OSError as error:
                passed.shut[path] = _said(error)
        waiting.extend(reversed(inside))
        audio, unsaid = _audio(files)
        if unsaid:
            passed.unsaid[relative] = unsaid
        if audio:
            yield relative, Listing(audio, cover_file(names))


def walk_one(root: Path, folder: str) -> dict[str, tuple[int, int]]:
    """One folder's audio files, as walk() sees them; none where it is gone, and an error of
    the disk is raised."""
    try:
        entries = _entries(root / folder)
    except FileNotFoundError, NotADirectoryError:
        return {}
    files, unsaid = _audio(entries)
    if unsaid and not files:
        raise OSError(unsaid)
    return files


def still_there(
    root: Path, folders: Iterable[str], skip: Iterable[str] = ()
) -> dict[str, Collection[str] | None]:
    """Those of these folders that are on the disk now, with their audio files' names; None in
    their place where the disk doesn't say. By the names a listing gives, not by asking for the
    folder, which a disk that ignores capitals answers for "band" where "Band" is."""
    others = {Path(s) for s in skip}
    inside: dict[str, set[str] | None] = {}

    def there(folder: str) -> bool | None:
        if not folder:
            return True
        parent, _, name = folder.rpartition("/")
        if parent not in inside:
            above = there(parent)
            gone = set[str]() if above is False else None
            inside[parent] = _folders_in(root / parent, others) if above else gone
        found = inside[parent]
        return None if found is None else name in found

    out: dict[str, Collection[str] | None] = {}
    for folder in folders:
        found = there(folder)
        if found:
            try:
                out[folder] = walk_one(root, folder).keys()
            except OSError:
                out[folder] = None
        elif found is None:
            out[folder] = None
    return out


def _folders_in(folder: Path, others: Collection[Path]) -> set[str] | None:
    """The folders in one that a walk goes into, by name; None where the disk doesn't say."""
    try:
        return {
            e.name
            for e in _entries(folder)
            if e.is_dir(follow_symlinks=False)
            and not left_out(e.name)
            and Path(e.path) not in others
        }
    except FileNotFoundError, NotADirectoryError:
        return set()
    except OSError:
        return None
