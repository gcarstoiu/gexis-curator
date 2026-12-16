# SPDX-License-Identifier: GPL-3.0-or-later
"""A plugin's package: the .tar.gz the catalogue lists (Phase 9, decision 0030).

The same check runs in two places: in the catalogue's pull request check, on every
version before a person reads it, and in the service, on the bytes it downloaded,
before anything is unpacked into the plugins folder. So a listed version is one the
curator accepts, and what is installed is what was read.

A package holds `plugin.json` at its top and the plugin's other files beside it:
regular files and folders only, nothing named twice, no links, devices or compiled
code, within the sizes below. Its manifest must pass the curator's own check
(plugins.read_manifest) and be of the python form.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import os
import shutil
import tarfile
import tempfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from .plugins import Plugin, Refused, read_manifest

# What a package may weigh, packed and unpacked, and how many files it may hold.
MAX_BYTES = 20 * 1024 * 1024
MAX_UNPACKED = 100 * 1024 * 1024
MAX_FILES = 5000
# Compiled code can't be read by the person who reviews a listing, and would tie the
# plugin to one processor.
_COMPILED_SUFFIXES = (".so", ".pyd", ".dll", ".dylib", ".exe", ".pyc", ".pyo")
_COMPILED_MAGIC = (b"\x7fELF", b"MZ", b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe", b"\xca\xfe\xba\xbe")


@dataclass(frozen=True)
class Checked:
    """A package that passed: its plugin, as the curator reads its manifest."""

    plugin: Plugin
    files: int
    unpacked: int


def _name(member: tarfile.TarInfo) -> PurePosixPath:
    raw = member.name
    if not raw or "\\" in raw or "\x00" in raw:
        raise Refused(f"{raw!r} isn't a usable name in the package.")
    path = PurePosixPath(raw)
    if path.is_absolute() or ".." in path.parts:
        raise Refused(f"{raw} points outside the package.")
    # `tar` names the top as ./ when packed from inside the folder.
    parts = [p for p in path.parts if p != "."]
    if not parts and member.isdir():
        return PurePosixPath(".")
    if not parts:
        raise Refused(f"{raw!r} isn't a usable name in the package.")
    if any(p.startswith(".") for p in parts):
        raise Refused(f"{raw} is hidden; a package holds no hidden files.")
    return PurePosixPath(*parts)


def _members(tar: tarfile.TarFile) -> list[tuple[PurePosixPath, tarfile.TarInfo]]:
    """Every member, checked before anything is read from it."""
    found: list[tuple[PurePosixPath, tarfile.TarInfo]] = []
    seen: set[PurePosixPath] = set()
    files = 0
    total = 0
    for member in tar.getmembers():
        path = _name(member)
        if path == PurePosixPath("."):
            continue
        if not (member.isfile() or member.isdir()):
            raise Refused(f"{member.name} is a link, device or pipe; a package holds only files.")
        if path in seen:
            raise Refused(f"{member.name} is in the package twice.")
        seen.add(path)
        if member.isfile():
            if path.suffix.lower() in _COMPILED_SUFFIXES:
                raise Refused(f"{member.name} is compiled code; a listing can't hold it.")
            files += 1
            total += member.size
            if files > MAX_FILES:
                raise Refused(f"It holds more than {MAX_FILES} files.")
            if total > MAX_UNPACKED:
                raise Refused(f"It unpacks to more than {MAX_UNPACKED // (1024 * 1024)} MB.")
        found.append((path, member))
    if not any(path == PurePosixPath("plugin.json") and m.isfile() for path, m in found):
        raise Refused("plugin.json is not at the top of the package.")
    return found


def unpack(archive: bytes, into: Path) -> Checked:
    """Check the package and unpack it into `into`, a folder that doesn't exist yet.
    Refused, with the reason, leaves nothing behind."""
    if len(archive) > MAX_BYTES:
        raise Refused(f"The package is larger than {MAX_BYTES // (1024 * 1024)} MB.")
    try:
        tar = tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz")  # noqa: SIM115 - closed below
    except (tarfile.TarError, OSError, EOFError) as error:
        raise Refused(f"The package isn't a readable .tar.gz ({error}).") from None
    into.mkdir(mode=0o700)
    try:
        with tar:
            try:
                members = _members(tar)
                for path, member in members:
                    target = into.joinpath(*path.parts)
                    if member.isdir():
                        target.mkdir(parents=True, exist_ok=True)
                        continue
                    target.parent.mkdir(parents=True, exist_ok=True)
                    source = tar.extractfile(member)
                    if source is None:
                        raise Refused(f"{member.name} can't be read from the package.")
                    with source, open(target, "xb") as out:
                        head = source.read(4)
                        if head.startswith(_COMPILED_MAGIC):
                            raise Refused(
                                f"{member.name} is compiled code; a listing can't hold it."
                            )
                        out.write(head)
                        shutil.copyfileobj(source, out)
            except (tarfile.TarError, OSError, EOFError) as error:
                raise Refused(f"The package can't be unpacked ({error}).") from None
        plugin = read_manifest(into)
        if plugin.form != "python":
            raise Refused("Only plugins of the python form are installed from a package.")
        return Checked(
            plugin=plugin,
            files=sum(1 for _, m in members if m.isfile()),
            unpacked=sum(m.size for _, m in members if m.isfile()),
        )
    except BaseException:
        shutil.rmtree(into, ignore_errors=True)
        raise


def check(archive: bytes) -> Checked:
    """Check a package without keeping it: the catalogue's pull request check."""
    with tempfile.TemporaryDirectory(prefix="curator-package-") as work:
        return unpack(archive, Path(work) / "plugin")


def pack(folder: Path) -> bytes:
    """A plugin folder as a package: plugin.json at the top, sorted, with fixed owners
    and times, so the same folder always gives the same bytes. For tests and authors."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w", format=tarfile.PAX_FORMAT) as tar:
        paths = sorted(p for p in folder.rglob("*") if "__pycache__" not in p.parts)
        for path in paths:
            relative = path.relative_to(folder).as_posix()
            info = tar.gettarinfo(str(path), arcname=relative)
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            info.mtime = 0
            info.mode = 0o755 if path.is_dir() else 0o644
            if path.is_file():
                with open(path, "rb") as data:
                    tar.addfile(info, data)
            else:
                tar.addfile(info)
    return gzip.compress(buffer.getvalue(), mtime=0)


def replace_folder(staged: Path, final: Path) -> None:
    """Put a staged plugin folder in place of `final`, whether or not one is there:
    the old one is moved aside first and removed once the new one is in."""
    old = final.with_name(f".old-{final.name}-{os.getpid()}")
    if final.exists():
        os.replace(final, old)
    os.replace(staged, final)
    shutil.rmtree(old, ignore_errors=True)


if __name__ == "__main__":
    # python -m gexis_curator.packages <plugin folder> <package.tar.gz>: package a plugin
    # folder for a catalogue listing, after the same check the catalogue runs.
    import sys

    if len(sys.argv) != 3:
        print("usage: python -m gexis_curator.packages <plugin folder> <package.tar.gz>")
        raise SystemExit(2)
    package = pack(Path(sys.argv[1]))
    try:
        checked = check(package)
    except Refused as reason:
        print(f"refused: {reason}")
        raise SystemExit(1) from None
    Path(sys.argv[2]).write_bytes(package)
    print(
        f"{sys.argv[2]}: {checked.plugin.id} {checked.plugin.version}, {len(package)} bytes, "
        f"sha256 {hashlib.sha256(package).hexdigest()}"
    )
