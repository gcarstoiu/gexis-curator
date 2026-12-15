# SPDX-License-Identifier: GPL-3.0-or-later
"""A generated library for the scale checks (Phase 8): albums of short silent MP3s from
the curator's fixture, with made-up names that the stand-in MusicBrainz (fake_mb.py)
answers for. Usage: make_library.py <output folder> <albums> <tracks per album>"""

import shutil
import sys
from pathlib import Path

from mediafile import MediaFile

FIXTURE = Path(__file__).parents[2] / "tests" / "fixtures" / "free" / "silence" / "silence.mp3"


def album_name(k: int) -> str:
    return f"Scale Album {k:05d}"


def artist_name(k: int) -> str:
    return f"Scale Artist {k % 500:03d}"


def main(out: Path, albums: int, tracks: int) -> None:
    for k in range(albums):
        folder = out / artist_name(k) / album_name(k)
        folder.mkdir(parents=True, exist_ok=True)
        for t in range(1, tracks + 1):
            path = folder / f"{t:02d} Track {t}.mp3"
            shutil.copyfile(FIXTURE, path)
            media = MediaFile(str(path))
            # Slightly off, as real files are: the match comes from MusicBrainz.
            media.title, media.album, media.artist = f"track {t}", album_name(k).lower(), artist_name(k)
            media.track = t
            media.save()
        if k % 1000 == 999:
            print(f"{k + 1} albums", flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]))
