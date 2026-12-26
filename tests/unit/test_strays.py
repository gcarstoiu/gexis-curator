# SPDX-License-Identifier: GPL-3.0-or-later
"""Tracks of an album stored in another album's folder (decision 0078): found the same way as
when every album was held against every other, and without the wait (rc.31 review)."""

import random
import time
from collections.abc import Collection, Mapping, Sequence
from typing import Any

from gexis_curator.proposals import _plain, strays


def as_it_was(
    albums: Sequence[Mapping[str, Any]], held: Collection[str] = ()
) -> dict[str, list[str]]:
    """Every album against every other: what strays did until release candidate 31."""
    out: dict[str, list[str]] = {}
    taken = set(held)
    for album in albums:
        missing = album.get("missing") or []
        if album.get("leave") or not missing:
            continue
        recordings = {m["recording"] for m in missing if m.get("recording")}
        titles = {_plain(m.get("title")) for m in missing}
        for other in albums:
            if other["folder"] == album["folder"]:
                continue
            for name in other.get("extra") or []:
                path = f"{other['folder']}/{name}" if other["folder"] else name
                if path in taken or path in (album.get("tried") or ()):
                    continue
                heard = (other.get("heard") or {}).get(name)
                tags = (other.get("tags") or {}).get(name) or {}
                if heard:
                    fits = bool(recordings & set(heard))
                else:
                    fits = (
                        _plain(tags.get("album")) == _plain(album.get("title"))
                        and _plain(tags.get("albumartist") or tags.get("artist"))
                        == _plain(album.get("artist"))
                        and _plain(tags.get("title")) in titles
                    )
                if fits:
                    out.setdefault(album["folder"], []).append(path)
                    taken.add(path)
    return out


def made(rng: random.Random, many: int, kinds: int) -> list[dict[str, Any]]:
    """Folders whose tracks went astray among each other: few names, so that many fit."""

    def name(of: str) -> str | None:
        return rng.choice(
            [f"{of} {rng.randrange(kinds)}", f"{of.upper()}-{rng.randrange(kinds)}", None]
        )

    albums = []
    for n in range(many):
        extra = [f"{t}.flac" for t in range(rng.randrange(4))]
        heard = {f: [f"rec {rng.randrange(kinds)}" for _ in range(rng.randrange(3))] for f in extra}
        tags = {
            f: {
                "album": name("Album"),
                "title": name("Song"),
                rng.choice(["artist", "albumartist"]): name("Artist"),
            }
            for f in extra
        }
        missing = [
            {"title": name("Song"), "recording": rng.choice([None, f"rec {rng.randrange(kinds)}"])}
            for _ in range(rng.randrange(3))
        ]
        albums.append(
            {
                "folder": "" if n == 3 else f"F{n}",
                "title": name("Album"),
                "artist": name("Artist"),
                "extra": extra,
                "heard": {k: v for k, v in heard.items() if rng.random() < 0.6},
                "tags": tags,
                "missing": missing,
                "leave": rng.random() < 0.1,
                "tried": [f"F{rng.randrange(many)}/0.flac" for _ in range(rng.randrange(3))],
            }
        )
    return albums


def test_the_same_tracks_in_the_same_order() -> None:
    rng = random.Random(128)
    found = 0
    for turn in range(400):
        albums = made(rng, rng.randrange(2, 25), rng.randrange(1, 6))
        held = {f"F{rng.randrange(25)}/1.flac" for _ in range(rng.randrange(4))}
        expected = as_it_was(albums, held)
        assert strays(albums, held) == expected, turn
        assert list(strays(albums, held)) == list(expected)
        found += sum(map(len, expected.values()))
    assert found > 1000


def test_thousands_of_folders_take_no_time() -> None:
    albums = made(random.Random(1), 4000, 3000)
    began = time.perf_counter()
    strays(albums)
    assert time.perf_counter() - began < 1
