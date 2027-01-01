# SPDX-License-Identifier: GPL-3.0-or-later
"""Workers for the tests of Undo: ones that take their time, and matches of a folder holding
two albums and of an album with a track in another's folder."""

import errno
import os
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from mediafile import MediaFile

from gexis_curator import applying, copying, writing
from gexis_curator.slots import SlotClient


def slow_undo(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    time.sleep(0.7)
    return applying.undo_album(subject, params, slots)


def lingering_undo(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """The files are back, and it has still to be told."""
    came = applying.undo_album(subject, params, slots)
    time.sleep(1.5)
    return came


def full_undo(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """Slow, and with no room on the disk as long as a file called full lies beside the
    library's folder; or ended by the system, as long as one called dies does."""
    time.sleep(0.4)
    beside = Path(params["roots"][0][0])
    if not params.get("look") and beside.with_name("full").exists():
        raise OSError(errno.ENOSPC, "No space left on device")
    if not params.get("look") and beside.with_name("dies").exists():
        os._exit(1)
    return applying.undo_album(subject, params, slots)


# The file that says which albums a worker dies at, and after how many of their files: a folder's
# last name and a number. What each worker was asked is noted beside it.
DIES = "CURATOR_TEST_DIES"


def _dies_at(subject: str) -> int | None:
    path = Path(os.environ[DIES])
    with path.with_name("asked").open("a") as asked:
        asked.write(f"{subject}\n")
    name, _, files = (path.read_text() if path.exists() else "").partition(" ")
    return int(files) if name and Path(subject).name == name else None


def _dying(real: Any, files: int) -> Any:
    """The system stops the worker at one of its files, the others on their way."""
    seen: list[int] = []

    def step(*given: Any, **more: Any) -> Any:
        seen.append(1)
        if len(seen) > files:
            time.sleep(0.3)
            os._exit(1)
        return real(*given, **more)

    return step


def dying_apply(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    if (files := _dies_at(subject)) is not None:
        # As a copy is to get its name; as a file written whole has just been copied; or as one is
        # to be moved.
        copying.Copier._settle = _dying(copying.Copier._settle, files)  # type: ignore[method-assign]
        writing.takes_its_place = _dying(writing.takes_its_place, files)
        writing.move = _dying(writing.move, files)
    return applying.apply_album(subject, params, slots)


def dying_undo(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """Not where it only tells what is back, nor where a look is all."""
    asked = not (params.get("stopped") or params.get("look") or params.get("cut_off"))
    if asked and (files := _dies_at(subject)) == 0:
        os._exit(1)
    elif asked and files is not None:
        applying._copy_gone = _dying(applying._copy_gone, files)
        writing.settled = _dying(writing.settled, files)
    return applying.undo_album(subject, params, slots)


def much_later_undo(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """Ten minutes after whatever a stop left."""
    applying.LEFT = -1.0
    return applying.undo_album(subject, params, slots)


def stumbling_undo(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """A disk that fails as a cover is moved, as long as a file called stumbles lies beside the
    library's folder."""
    real = writing.move

    def move(source: Path, target: Path, across: Any = None) -> list[Path]:
        if source.name == "cover.jpg" and Path(params["root"]).with_name("stumbles").exists():
            raise OSError(errno.EIO, "Input/output error")
        return real(source, target, across)

    writing.move = move
    try:
        return applying.undo_album(subject, params, slots)
    finally:
        writing.move = real


def slow_apply(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """A disk that takes its time over each file."""
    real = writing.move

    def move(source: Path, target: Path, across: Any = None) -> list[Path]:
        time.sleep(1)
        return real(source, target, across)

    writing.move = move
    try:
        return applying.apply_album(subject, params, slots)
    finally:
        writing.move = real


def full_apply(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """A disk with no room for the second file, as long as a file called full lies beside the
    library's folder."""
    full, real = Path(params["root"]).with_name("full"), writing.write_copy
    written = []

    def write(source: Path, *more: Any) -> Any:
        written.append(source)
        if full.exists() and len(written) > 1:
            raise OSError(errno.ENOSPC, "No space left on device")
        return real(source, *more)

    writing.write_copy = write  # type: ignore[assignment]
    try:
        return applying.apply_album(subject, params, slots)
    finally:
        writing.write_copy = real


def _changes(root: Path, folder: str, names: list[str], album: str, release: str) -> list[Any]:
    out = []
    for n, name in enumerate(names, 1):
        media = MediaFile(str(root / folder / name))
        new = {
            "title": f"{album} {n}",
            "artist": "Band",
            "album": album,
            "albumartist": "Band",
            "track": n,
            "year": 2001,
            "mb_albumid": release,
            "mb_trackid": f"{release}-{n}",
        }
        tags = [
            {"field": f, "from": getattr(media, f) or None, "to": to}
            for f, to in new.items()
            if getattr(media, f) != to
        ]
        to = f"Band/2001 - {album}/{n:02d} {album} {n}{Path(name).suffix}"
        out.append(
            {
                "file": name,
                "tags": tags,
                "path": {"from": f"{folder}/{name}", "to": to},
                "names": {k: v for k, v in new.items() if not k.startswith("mb_")},
            }
        )
    return out


def _candidate(album: str, release: str, tracks: int, extra: list[str]) -> dict[str, Any]:
    return {
        "release": release,
        "title": album,
        "artist": "Band",
        "year": 2001,
        "distance": 0.0,
        "tracks": tracks,
        "acoustid": {"files": 0, "agree": 0},
        "files": [],
        "extra_files": extra,
    }


def of_discs(subject: str, params: Mapping[str, Any], _slots: SlotClient) -> dict[str, Any]:
    """A folder that holds the discs of one album, named as it is."""
    root = Path(params["root"])
    names = sorted(p.relative_to(root / subject).as_posix() for p in root.glob(f"{subject}/*/*"))
    album, release = Path(subject).name, "rel-discs"
    changes = _changes(root, subject, names, album, release)
    chosen = {"release": release, "cover": None, "changes": changes}
    seen = {"acoustid": False, "files": len(names), "recordings": 0, "state": "sure"}
    return {**seen, "candidates": [_candidate(album, release, len(names), [])], "chosen": chosen}


def twice(subject: str, params: Mapping[str, Any], _slots: SlotClient) -> dict[str, Any]:
    """A folder with one album as FLAC and as MP3, found as two copies of it."""
    root, release = Path(params["root"]), "rel-twice"
    names = sorted(p.name for p in (root / subject).iterdir())
    changes, parts = [], []
    for kind in (".flac", ".mp3"):
        mine = [n for n in names if n.endswith(kind)]
        changes += _changes(root, subject, mine, subject, release)
        one = _candidate(subject, release, len(mine), [])
        parts.append({"release": release, "cover": None, "files": mine, "candidates": [one]})
    chosen = {"release": release, "cover": None, "changes": changes, "parts": parts}
    seen = {"acoustid": False, "files": len(names), "recordings": 0, "state": "sure"}
    return {**seen, "candidates": parts[0]["candidates"], "chosen": chosen}


def match(subject: str, params: Mapping[str, Any], _slots: SlotClient) -> dict[str, Any]:
    """Mixed: files a… and b… are two albums; Lacks: its last track is Guest's file z.mp3;
    Extra: a file memo.mp3 on no track; any other folder is one album of its name."""
    root = Path(params["root"])
    seen = {"acoustid": False, "files": 1, "recordings": 0, "state": "sure"}
    names = sorted(p.name for p in (root / subject).iterdir() if p.suffix in (".mp3", ".flac"))
    if subject == "Mixed":
        parts, changes = [], []
        for album in ("Ayr", "Bute"):
            mine = [n for n in names if n[0] == album[0].lower()]
            release = f"rel-{album}"
            changes += _changes(root, subject, mine, album, release)
            one = _candidate(album, release, len(mine), [])
            parts.append({"release": release, "cover": None, "files": mine, "candidates": [one]})
        chosen = {"release": "rel-Ayr", "cover": None, "changes": changes, "parts": parts}
        return {**seen, "candidates": parts[0]["candidates"], "chosen": chosen}
    extra = [n for n in names if n == "memo.mp3"]
    release = f"rel-{subject}"
    changes = _changes(root, subject, [n for n in names if n not in extra], subject, release)
    if subject == "Lacks":
        [first, last] = _changes(root, "Guest", ["y own.mp3", "z.mp3"], subject, release)
        assert first["file"] == "y own.mp3"
        n = len(changes) + 1
        for tag in last["tags"]:
            if tag["field"] == "track":
                tag["to"] = n
        last["path"]["to"] = f"Band/2001 - {subject}/{n:02d} last.mp3"
        last["names"]["track"] = n
        changes.append({**last, "folder": "Guest"})
    found = _candidate(subject, release, len(changes), extra)
    return {
        **seen,
        "candidates": [found],
        "chosen": {"release": release, "cover": None, "changes": changes},
    }
