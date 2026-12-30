# SPDX-License-Identifier: GPL-3.0-or-later
"""The curator's own files in its data folder, and whether it can open them.

A backup copied back as administrator, or another PUID, leaves them to another user. Started
as root, the container's start script gives them to the right one (docker/entrypoint.sh,
which has the same list); where it can't, this says what is wrong and what puts it right.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Iterator
from pathlib import Path

DATABASE = ("curator.db", "curator.db-wal", "curator.db-shm")
# Plugins are read, and only the catalogue's are written: one placed by hand may stay another's,
# but not the folder they are in, or none can be installed, updated or removed.
PLUGINS = "plugins"
OWN = (
    *DATABASE,
    "password",
    "artists",
    "catalogue",
    "covers",
    "find-art",
    "logs",
    "models",
    PLUGINS,
    "refresh",
    "undo-images",
    "uploads",
)


def _parts(top: Path) -> Iterator[Path]:
    yield top
    if top.is_dir() and not top.is_symlink():
        for folder, folders, files in os.walk(top):
            for name in (*folders, *files):
                yield Path(folder, name)


def _opens(path: Path, write: bool) -> bool:
    if path.is_symlink():
        return True
    wanted = os.R_OK | (os.W_OK if write else 0) | (os.X_OK if path.is_dir() else 0)
    return os.access(path, wanted)


def shut(folder: Path) -> dict[str, Path]:
    """What the service's user can't open, by its name in the data folder ("." for the folder
    itself), with the first of it that is shut."""
    found = {} if _opens(folder, True) else {".": folder}
    for name in OWN:
        for path in _parts(folder / name):
            write = name != PLUGINS or path == folder / PLUGINS
            if os.path.lexists(path) and not _opens(path, write):
                found[name] = path
                break
    return found


def said(folder: Path, found: dict[str, Path]) -> str:
    """What is wrong, and the command that puts it right."""
    if os.statvfs(folder).f_flag & os.ST_RDONLY:
        return (
            f"The curator can't write in its data folder, {folder}: it is given to the container"
            " read-only. Take the “:ro” or “read only” off it in the container's settings."
        )
    user, group = os.geteuid(), os.getegid()
    names = " ".join(name for name in found if name != ".")
    # Another's by its owner, or the curator's own with its rights taken away.
    owners = {p.lstat().st_uid for p in found.values()} - {user}
    does = f"chown{{}} {user}:{group}" if owners else "chmod{} u+rwX"
    commands = [f"{does.format('')} ."] if "." in found else []
    commands += [f"{does.format(' -R')} {names}"] if names else []
    what = f"its data folder, {folder}" if not names else f"its data in {folder}: {names}"
    whose = f" and these belong to user {min(owners)}" if owners else ""
    return (
        f"The curator can't open {what}.\n"
        f"It runs as user {user}{whose}. Nothing is lost.\n"
        f"To put it right, open a terminal on the server, in the folder that the container has as"
        f" {folder}, run this there as administrator, and start the container again:\n\n"
        f"    {' && '.join(commands)}\n"
    )


def tell(folder: Path) -> dict[str, Path]:
    """What can't be opened, said in the container's output as it is: the log would blank the
    folder and the command with it."""
    found = shut(folder)
    if found:
        print(said(folder, found), file=sys.stderr, flush=True)
    return found
