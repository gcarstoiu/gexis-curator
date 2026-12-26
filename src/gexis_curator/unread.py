# SPDX-License-Identifier: GPL-3.0-or-later
"""Music files that can't be read (decision 0105): what is wrong with each, in words, found by
reading it again from beginning to end; and putting them together in one folder, quarantine,
where they can be looked at and no player finds them.

A library the curator changes has its files moved there, which each album's Changes can undo.
A folder that albums are only copied from is never changed (0004): the files are copied, and
no longer listed.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from aiohttp import web

from .body import NO_LIBRARY, UNEXPECTED, read_json, refuse
from .jobs import SCHEDULER_KEY, plain
from .library import SERVICE_KEY, LibraryService, resolve
from .scan import read_file
from .slots import SlotClient
from .sources import SOURCES_KEY

# The hidden folder of a library that files were moved aside to before 0105, and still are
# where no other folder can be made beside the library.
INSIDE = ".quarantine"
NAME = "Quarantine"
# Where the user last had them put.
SETTING = "quarantine.folder"

CHUNK = 1 << 20
# How long the files are read whole for, in all; those left are known by their beginning.
LONG = 60.0

_MB = 1 << 20


def _size(n: int) -> str:
    if n < 1024:
        return f"{n} bytes"
    return f"{n / _MB:,.1f} MB" if n >= _MB else f"{n / 1024:,.0f} KB"


def _tagged(head: bytes) -> int:
    """The length of the ID3 tag a file begins with, 0 without one."""
    if head[:3] != b"ID3" or len(head) < 10:
        return 0
    return 10 + ((head[6] << 21) | (head[7] << 14) | (head[8] << 7) | head[9])


# What a file begins with, whatever its name says: the sort of file, and its ending; no
# ending where it is no music.
_BEGINS: tuple[tuple[bytes, str, str], ...] = (
    (b"fLaC", "a FLAC file", ".flac"),
    (b"OggS", "an Ogg file", ".ogg"),
    (b"RIFF", "a WAV file", ".wav"),
    (b"FORM", "an AIFF file", ".aiff"),
    (b"MAC ", "a Monkey’s Audio file", ".ape"),
    (b"wvpk", "a WavPack file", ".wv"),
    (b"DSD ", "a DSF file", ".dsf"),
    (bytes.fromhex("3026b2758e66cf11"), "a WMA file", ".wma"),
    (b"\x89PNG", "a picture", ""),
    (b"\xff\xd8\xff", "a picture", ""),
    (b"GIF8", "a picture", ""),
    (b"%PDF", "a PDF", ""),
    (b"PK\x03\x04", "a ZIP archive", ""),
    (b"Rar!", "a RAR archive", ""),
    (b"7z\xbc\xaf", "a 7-Zip archive", ""),
    (b"\x00\x05\x16\x07", "a file macOS keeps beside another", ""),
)


def _sort_of(head: bytes, inside: bytes) -> tuple[str, str] | None:
    """What sort of file it is by how it begins; inside: what follows its ID3 tag."""
    for begins, what, ending in _BEGINS:
        if inside.startswith(begins):
            return what, ending
    if inside[4:8] == b"ftyp":
        return "an MP4 (M4A) file", ".m4a"
    if len(inside) > 1 and inside[0] == 0xFF and inside[1] & 0xE6 in (0xE2, 0xE4):
        return "an MP3 file", ".mp3"
    start = head[:512].lstrip().lower()
    if start.startswith((b"<!doctype", b"<html", b"<?xml", b"{")):
        return "a web page or an answer of a server", ""
    if head and all(c in b"\t\n\r" or 32 <= c < 127 for c in head[:512]):
        return "a text file", ""
    return None


def _said(error: OSError) -> str:
    return error.strerror or type(error).__name__


def look_at(path: Path, until: float) -> dict[str, Any]:
    """One file read again: whether it can be read now, else what is wrong with it. kind:
    'disk' for a failing disk, else 'file'."""
    try:
        size = path.stat().st_size
        with path.open("rb") as f:
            head = f.read(1 << 16)
            tag = _tagged(head)
            f.seek(tag)
            inside = f.read(1 << 16) if tag else head
            # Read to its end, as a disk can fail further in.
            zeros, pos, read = 0, 0, True
            f.seek(0)
            leading = True
            while True:
                if time.monotonic() > until:
                    read = False
                    break
                try:
                    chunk = f.read(CHUNK)
                except OSError as error:
                    return {
                        "kind": "disk",
                        "size": size,
                        "why": f"The disk gave an error {_size(pos)} into it ({_said(error)}).",
                    }
                if not chunk:
                    break
                if leading:
                    bare = chunk.lstrip(b"\0")
                    zeros += len(chunk) - len(bare)
                    leading = not bare
                pos += len(chunk)
    except FileNotFoundError:
        return {"kind": "gone", "size": 0, "why": "It is gone since the last check."}
    except OSError as error:
        return {"kind": "disk", "size": 0, "why": f"The disk didn’t give it ({_said(error)})."}
    found = read_file(path)
    if "error" not in found:
        return {"kind": "well", "size": size, "why": "It can be read now.", "read": found}
    # Whether it plays all the same, as a sort of file that holds no tags does.
    if (sort := _tagless(inside)) is not None:
        why = f"It plays, but it is {sort}, which the curator can’t write tags to. It can stay."
        return {"kind": "file", "plays": True, "size": size, "why": why}
    why = _wrong(path, size, head, inside, zeros, read)
    if zeros < size and time.monotonic() < until and _plays(path):
        why = "It plays, but the curator can’t make out its tags, nor write any. It can stay."
        return {"kind": "file", "plays": True, "size": size, "why": why}
    return {"kind": "file", "size": size, "why": why}


def _tagless(inside: bytes) -> str | None:
    """A sort of music file that plays and that mediafile, and so beets, has no tags for."""
    if inside.startswith(b"OggS") and b"\x7fFLAC" in inside[:128]:
        return "FLAC sound in an Ogg file"
    pos = 0
    for _ in range(4):  # frames of AAC (ADTS) in a row, each saying its length
        head = inside[pos : pos + 7]
        if len(head) < 7 or head[0] != 0xFF or head[1] & 0xF6 != 0xF0:
            return None
        pos += max(7, (head[3] & 3) << 11 | head[4] << 3 | head[5] >> 5)
    return "AAC sound without an M4A file around it"


def _plays(path: Path) -> bool:
    """Whether the decoder that takes fingerprints makes music of its first seconds."""
    try:
        done = subprocess.run(  # noqa: S603
            ["fpcalc", "-length", "10", str(path)],  # noqa: S607
            capture_output=True,
            timeout=10,
            check=False,
        )
    except OSError, subprocess.SubprocessError:
        return False
    return done.returncode == 0 and b"FINGERPRINT=" in done.stdout


def _cut_short(path: Path, size: int) -> int | None:
    """How long an MP4 file says it is, where that is longer than it is: its parts each say
    their length, and the one that says what it holds is often the last."""
    pos = 0
    with path.open("rb") as f:
        while pos + 8 <= size:
            f.seek(pos)
            head = f.read(16)
            length = int.from_bytes(head[:4], "big")
            if length == 1:
                length = int.from_bytes(head[8:16], "big")
            if length < 8:
                return None
            pos += length
    return pos if pos > size else None


def _wrong(path: Path, size: int, head: bytes, inside: bytes, zeros: int, read: bool) -> str:
    ending = path.suffix.lower()
    if not size:
        return "It is empty: nothing of it was ever copied, or it was lost."
    if (read and zeros == size) or (not read and not head.strip(b"\0")):
        return "It holds only zeros: the copy or download that made it never finished."
    sort = _sort_of(head, inside)
    if sort is not None and not sort[1]:
        return f"It is {sort[0]}, not music."
    if sort is not None and sort[1] != ending and not (sort[1] == ".ogg" and ending == ".opus"):
        return f"It is {sort[0]}, named {ending}. With the ending {sort[1]} it can be read."
    if zeros > 4096:
        return f"Its first {_size(zeros)} of {_size(size)} are zeros: it is damaged."
    if size < 4096:
        return f"It ends at once: {_size(size)} are all there is of it."
    if sort is None:
        return "Nothing in it is music the curator knows: it is damaged, or another sort of file."
    if sort[1] == ".m4a" and (meant := _cut_short(path, size)) is not None:
        return f"It was cut short: {_size(size)} of {_size(meant)} are there, too few to play."
    return "Its beginning is damaged, so players can’t tell what it holds."


def look(_subject: str, params: Mapping[str, Any], _slots: SlotClient) -> list[dict[str, Any]]:
    """The question the list asks as it opens: every file read again, and what is wrong."""
    root, until = Path(params["root"]), time.monotonic() + LONG
    return [
        {"folder": f["folder"], "name": f["name"]} | look_at(root / f["folder"] / f["name"], until)
        for f in params["files"]
    ]


# The service's side ----------------------------------------------------------------


def _files(service: LibraryService, library: int) -> list[dict[str, str]]:
    """The library's files that couldn't be read, but for those the user had left."""
    libraries = service.libraries
    ignored = libraries.ignored(library)
    return [
        {"folder": folder, "name": name}
        for folder, name in libraries.unreadable(library)
        if name not in ignored.get(folder, ())
    ]


def place_for(service: LibraryService, library: Mapping[str, Any], kept: str | None) -> Path:
    """Where the files go: where the user last had them put; else a folder beside the
    library's, where no player looks; else, where none can be made there, a hidden one in it."""
    if kept and (found := resolve(kept, service.folders)) is not None and _may(found[0]):
        return found[0]
    home = Path(service.libraries.landing(dict(library))["folder"])
    beside = home.parent / NAME
    inside_a_mount = any(m == home.parent or m in home.parent.parents for m in service.folders)
    if inside_a_mount and _may(beside) and not _in_a_library(service, beside):
        return beside
    return home / INSIDE


def _may(folder: Path) -> bool:
    """Whether files can be written there, the folder made if it isn't there."""
    at = folder if folder.exists() else folder.parent
    return at.is_dir() and os.access(at, os.W_OK)


def _in_a_library(service: LibraryService, folder: Path) -> bool:
    homes = [Path(os.path.realpath(lib["folder"])) for lib in service.libraries.all(counts=False)]
    return any(folder == h or h in folder.parents for h in homes)


async def show(request: web.Request) -> web.Response:
    """The files that can't be read, each read again now, and where quarantine would be."""
    service = request.app[SERVICE_KEY]
    library = service.libraries.found(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    number = int(library["id"])
    files = await asyncio.to_thread(_files, service, number)
    if "name" in request.query:  # one of them, from the health report
        asked = (request.query.get("folder", ""), request.query["name"])
        files = [f for f in files if (f["folder"], f["name"]) == asked]
    looked: list[dict[str, Any]] = []
    if files:
        params = {"root": library["folder"], "files": files}
        outcome, looked, _ = await request.app[SCHEDULER_KEY].ask("unread", "unread", "", params)
        if outcome != "done":
            return refuse("failed", f"the files couldn’t be read again: {plain(str(looked))}", 502)
    # Those that can be read now, or are gone, are the library's as they are.
    for one in looked:
        if (read := one.pop("read", None)) is not None:
            service.libraries.keep(number, one["folder"], [read])
    kept = request.app[SOURCES_KEY].get(SETTING)
    to = await asyncio.to_thread(place_for, service, library, kept)
    return web.json_response(
        {
            "files": [f for f in looked if f["kind"] in ("file", "disk")],
            "well": sum(1 for f in looked if f["kind"] == "well"),
            "to": str(to),
            "how": "copy" if library["mode"] == "copy" else "move",
            "root": library["folder"],
        }
    )


async def quarantine(request: web.Request) -> web.Response:
    """Have files that can't be read put in quarantine: all of them, or those named."""
    service = request.app[SERVICE_KEY]
    body = await read_json(request, {"files": list, "to": str}, optional=("to",))
    library = service.libraries.found(int(request.match_info["id"]))
    if library is None:
        return refuse("not found", NO_LIBRARY, 404)
    settings = request.app[SOURCES_KEY]
    to = place_for(service, library, settings.get(SETTING))
    if body.get("to") and body["to"] != str(to):
        found = resolve(body["to"], service.folders)
        if found is None or not found[0].is_dir():
            return refuse("folder", "that folder can’t be used. Choose another.", 422)
        to = found[0]
        if _in_a_library(service, to):
            return refuse(
                "library",
                "that folder is in a library, where players find what is in it. Choose one "
                "outside it.",
                422,
            )
        settings.put(SETTING, str(to))
    if not _may(to):
        return refuse("readonly", "nothing can be written there. Choose another folder.", 422)
    there = {(f["folder"], f["name"]) for f in _files(service, int(library["id"]))}
    names: dict[str, list[str]] = {}
    whys: dict[str, dict[str, str]] = {}
    for one in body["files"]:
        if not isinstance(one, dict):
            return refuse("files", UNEXPECTED, 422)
        folder, name = str(one.get("folder")), str(one.get("name"))
        if (folder, name) in there:
            names.setdefault(folder, []).append(name)
            whys.setdefault(folder, {})[name] = str(one.get("why") or "")[:300]
    if not names:
        return refuse("nothing", "those files can be read now, or are gone. Reload the page.", 409)
    jobs = service.jobs
    params = {
        "library": library["id"],
        "albums": len(names),
        "quarantine": str(to),
        "copy": library["mode"] == "copy",
        "names": names,
        "whys": whys,
    }
    job = jobs.add(f"{library['id']}:you", "apply", list(names), params)
    request.app[SCHEDULER_KEY].poke()
    files = sum(map(len, names.values()))
    return web.json_response({"job": jobs.get(job), "files": files, "to": str(to)}, status=202)


def add_routes(app: web.Application) -> None:
    app.router.add_get(r"/api/libraries/{id:\d+}/unreadable", show)
    app.router.add_post(r"/api/libraries/{id:\d+}/quarantine", quarantine)
