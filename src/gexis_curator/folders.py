# SPDX-License-Identifier: GPL-3.0-or-later
"""Browsing the folders mounted into the container (George, 16 December 2026): a
library's folder, where its copies go and an image for an album's cover are chosen by
opening folders, not by typing a path (decision 0040).

Only what is inside a mounted folder is shown or accepted, after links are resolved.
Hidden entries and links are left out, as the scan leaves them out. A library can be any
folder inside a mount, but never one inside another library, nor one holding another.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from aiohttp import web

from .applying import dimensions
from .body import NO_FOLDER, UNEXPECTED, refuse
from .library import SERVICE_KEY, destination, library_fault, resolve
from .listing import AUDIO

# The images a cover can be: JPEG and PNG, which every player reads embedded.
COVER_IMAGES = frozenset({".jpg", ".jpeg", ".png"})
# A folder lists at most this many entries; past them it says how many more there are.
SHOWN = 2000
# Subfolders whose own contents are counted; past them a row shows its name only, so a
# folder of thousands doesn't open thousands more.
COUNTED = 300
# Enough of an image's start for its size: a JPEG's frame header can follow a large
# block of camera data.
HEADER = 262144
# An image larger than this isn't offered as a cover.
LARGEST = 32 * 1024 * 1024
PURPOSES = ("library", "copies", "cover", "quarantine")


def _count(path: Path) -> dict[str, int]:
    folders = music = images = 0
    try:
        with os.scandir(path) as entries:
            for entry in entries:
                if entry.name.startswith(".") or entry.is_symlink():
                    continue
                if entry.is_dir(follow_symlinks=False):
                    folders += 1
                elif entry.is_file(follow_symlinks=False):
                    suffix = Path(entry.name).suffix.lower()
                    music += suffix in AUDIO
                    images += suffix in COVER_IMAGES
    except OSError:
        pass
    return {"folders": folders, "music": music, "images": images}


def _image(path: Path) -> dict[str, Any] | None:
    try:
        size = path.stat().st_size
        if size > LARGEST:
            return None
        with path.open("rb") as f:
            found = dimensions(f.read(HEADER))
    except OSError:
        return None
    if found is None:
        return None
    width, height = found
    return {"name": path.name, "path": str(path), "width": width, "height": height, "bytes": size}


class Rules:
    """What may be chosen for one purpose: a library's folder, where copies go (outside
    the library's own folder, `exclude`), where files that can't be read go (outside every
    library, decision 0105), or a cover image (anything may be opened)."""

    def __init__(
        self, purpose: str, libraries: Sequence[Mapping[str, Any]], exclude: Path | None
    ) -> None:
        self.purpose = purpose
        self.libraries = libraries
        self.exclude = exclude

    def why(self, folder: Path) -> dict[str, str]:
        """Why a folder can't be chosen, and whether it can still be opened."""
        if self.purpose == "library":
            fault, name = library_fault(folder, self.libraries)
            # A folder holding a library can be opened to reach the folders beside it.
            return {"why": fault, "library": name, "open": "yes" if fault == "holds" else "no"}
        if self.purpose == "copies":
            fault, there = destination(folder, self.exclude, self.libraries)
            name = str(there["name"]) if fault and there else ""
            # One that holds a library can be opened to reach the folders beside it.
            return {
                "why": fault,
                "library": name,
                "open": "no" if fault not in ("", "holds") else "yes",
            }
        if self.purpose == "quarantine":
            fault, name = library_fault(folder, self.libraries)
            if fault == "holds":
                fault = ""  # a folder beside the libraries, such as the one they are in
            if not fault and not os.access(folder, os.W_OK):
                fault = "readonly"
            opens = "no" if fault in ("taken", "inside") else "yes"
            return {"why": fault, "library": name if fault else "", "open": opens}
        return {"why": "", "library": "", "open": "yes"}

    def note(self, folder: Path) -> str:
        """For copies: the library they'd land in, whose way of writing they follow."""
        if self.purpose != "copies":
            return ""
        for library in self.libraries:
            home = Path(os.path.realpath(library["folder"]))
            if folder == home or home in folder.parents:
                return str(library["name"])
        return ""


def listing(path: str, purpose: str, mounts: Sequence[Path], rules: Rules) -> dict[str, Any] | None:
    """One folder as the explorer shows it, or the mounted folders when no path is given;
    None when the path can't be shown."""
    if not path:
        rows = []
        for mount in mounts:
            real = Path(os.path.realpath(mount))
            gone = {"why": "gone", "library": "", "open": "no"}
            rule = rules.why(real) if real.is_dir() else gone
            rows.append(
                {
                    "name": str(mount),
                    "path": str(real),
                    "writable": os.access(real, os.W_OK),
                    "into": rules.note(real),
                    **_count(real),
                    **rule,
                }
            )
        return {"path": None, "crumbs": [], "folders": rows, "images": [], "more": 0, "here": None}
    found = resolve(path, mounts)
    if found is None or not found[0].is_dir():
        return None
    real, mount = found
    try:
        with os.scandir(real) as scanned:
            entries = sorted(
                (e for e in scanned if not e.name.startswith(".") and not e.is_symlink()),
                key=lambda e: (e.name.casefold(), e.name),
            )
    except OSError:
        return None
    subfolders = [e for e in entries if e.is_dir(follow_symlinks=False)]
    rows = []
    for n, entry in enumerate(subfolders[:SHOWN]):
        child = real / entry.name
        rows.append(
            {
                "name": entry.name,
                "path": str(child),
                **(_count(child) if n < COUNTED else {}),
                **rules.why(child),
            }
        )
    images: list[dict[str, Any]] = []
    if purpose == "cover":
        for entry in entries:
            if entry.is_file(follow_symlinks=False) and Path(entry.name).suffix.lower() in (
                COVER_IMAGES
            ):
                image = _image(real / entry.name)
                if image is not None:
                    images.append(image)
    crumbs = [{"name": str(mount), "path": str(mount)}]
    here = mount
    for part in real.relative_to(mount).parts:
        here = here / part
        crumbs.append({"name": part, "path": str(here)})
    return {
        "path": str(real),
        "crumbs": crumbs,
        "folders": rows,
        "images": images[:SHOWN],
        "more": max(0, len(subfolders) - SHOWN),
        "here": {
            **_count(real),
            "writable": os.access(real, os.W_OK),
            "into": rules.note(real),
            **rules.why(real),
        },
    }


async def browse(request: web.Request) -> web.Response:
    """A folder's subfolders (and for a cover, its images), or the mounted folders."""
    service = request.app[SERVICE_KEY]
    purpose = request.query.get("purpose", "library")
    if purpose not in PURPOSES:
        return refuse("purpose", UNEXPECTED, 422)
    exclude = None
    if request.query.get("exclude"):
        excluded = resolve(request.query["exclude"], service.folders)
        exclude = excluded[0] if excluded else None
    rules = Rules(purpose, service.libraries.all(counts=False), exclude)
    shown = await asyncio.to_thread(
        listing, request.query.get("path", ""), purpose, service.folders, rules
    )
    if shown is None:
        return refuse("not found", NO_FOLDER, 404)
    return web.json_response(shown)


async def image(request: web.Request) -> web.StreamResponse:
    """An image inside a mounted folder, for the explorer's thumbnails."""
    found = resolve(request.query.get("path", ""), request.app[SERVICE_KEY].folders)
    if (
        found is None
        or found[0].suffix.lower() not in COVER_IMAGES
        or not found[0].is_file()
        or found[0].stat().st_size > LARGEST
    ):
        return refuse("not found", "that picture isn’t there any more.", 404)
    response = web.FileResponse(found[0])
    response.headers["Cache-Control"] = "private, max-age=300"
    return response


def add_routes(app: web.Application) -> None:
    app.router.add_get("/api/browse", browse)
    app.router.add_get("/api/browse/image", image)
