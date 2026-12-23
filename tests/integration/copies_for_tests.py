# SPDX-License-Identifier: GPL-3.0-or-later
"""Made-up copies of releases on the disk, for the tests of deleting one (decision 0087), and
workers that end half-way, as when the service or the machine stops."""

import io
import os
import shutil
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from mediafile import Image, ImageType, MediaFile
from PIL import Image as Drawn

from gexis_curator import deleting
from gexis_curator.slots import SlotClient

SILENCE = Path(__file__).parents[1] / "fixtures" / "free" / "silence"


def picture(side: int, colour: str = "teal", kind: str = "JPEG") -> bytes:
    out = io.BytesIO()
    Drawn.new("RGB", (side, side), colour).save(out, kind)
    return out.getvalue()


def make(
    folder: Path,
    release: str | None,
    tracks: Sequence[int] = (1, 2, 3),
    kind: str = "flac",
    *,
    cover: int = 0,
    inside: int = 0,
    disc: int | None = None,
    album: str = "Paper Lanterns",
    total: int | None = None,
) -> Path:
    """An album's folder: a file for each track, naming the release unless it is None."""
    folder.mkdir(parents=True, exist_ok=True)
    for n in tracks:
        path = folder / f"{n:02d} Song {n}.{kind}"
        shutil.copyfile(SILENCE / f"silence.{kind}", path)
        media = MediaFile(str(path))
        media.title, media.album, media.track = f"Song {n}", album, n
        media.artist = media.albumartist = "Kite Season"
        media.year, media.tracktotal = 2012, total
        if disc:
            media.disc = disc
        if release:
            media.mb_albumid, media.mb_trackid = release, f"recording-{disc or 1}-{n}"
        if inside:
            media.images = [Image(picture(inside), type=ImageType.front)]
        media.save()
    if cover:
        (folder / "cover.jpg").write_bytes(picture(cover))
    return folder


def candidate(
    release: str, tracks: Sequence[int] = (1, 2, 3), kind: str = "flac", extra: Sequence[str] = ()
) -> dict[str, Any]:
    """What a match keeps of a folder made here."""
    return {
        "release": release,
        "source": "MusicBrainz",
        "title": "Paper Lanterns",
        "artist": "Kite Season",
        "year": 2012,
        "media": "CD",
        "distance": 0.01,
        "tracks": 3,
        "acoustid": {"files": 0, "agree": 0},
        "files": [
            {
                "file": f"{n:02d} Song {n}.{kind}",
                "track": n,
                "disc": 1,
                "recording": f"recording-1-{n}",
            }
            for n in tracks
        ],
        "extra_files": list(extra),
    }


def tree(folder: Path) -> dict[str, bytes | str]:
    """Everything under a folder: its bytes, or where a link points."""
    out: dict[str, bytes | str] = {}
    for here, folders, names in os.walk(folder):
        for name in sorted([*names, *(f for f in folders if (Path(here) / f).is_symlink())]):
            path = Path(here) / name
            key = path.relative_to(folder).as_posix()
            out[key] = f"-> {os.readlink(path)}" if path.is_symlink() else path.read_bytes()
    return out


def _after(gone: int, end: Any) -> None:
    """The worker's end once it has deleted this many files."""
    real, count = os.unlink, [0]

    def unlink(path: Any, *args: Any, **kwargs: Any) -> None:
        name = os.path.basename(os.fspath(path))
        if not name.startswith(deleting.PROBE) and not name.endswith(".curator-new"):
            if count[0] == gone:
                end()
            count[0] += 1
        real(path, *args, **kwargs)

    os.unlink = unlink


def dies(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """The worker is killed after two files."""
    _after(2, lambda: os._exit(1))
    return deleting.delete_copy(subject, params, slots)


def hangs(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """The disk stops answering after two files, until the service is stopped."""
    _after(2, lambda: time.sleep(600))
    return deleting.delete_copy(subject, params, slots)


def slow(subject: str, params: Mapping[str, Any], slots: SlotClient) -> dict[str, Any]:
    """Long enough on each copy for the job to be cancelled meanwhile."""
    time.sleep(1)
    return deleting.delete_copy(subject, params, slots)
