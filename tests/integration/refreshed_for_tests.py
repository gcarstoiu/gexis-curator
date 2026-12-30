# SPDX-License-Identifier: GPL-3.0-or-later
"""MusicBrainz's releases and covers of any size, for the tests of a refresh: the world of
world_for_tests.py, read anew for each request, so that a test can change what a source has
between two jobs of the same worker."""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import world_for_tests as before
from world_for_tests import WORLD, World, ident

from gexis_curator import jobs
from gexis_curator.slots import SlotClient


def picture(seed: int, side: int) -> bytes:
    """A JPEG whose pattern is the seed's: the same at any size, unlike any other's."""
    import io
    import random

    from PIL import Image

    rolled = random.Random(seed)
    small = Image.new("L", (9, 9))
    small.putdata([rolled.randrange(256) for _ in range(81)])
    out = io.BytesIO()
    small.resize((side, side)).convert("RGB").save(out, "JPEG", quality=90)
    return out.getvalue()


def _credit(names: list[str]) -> list[dict[str, Any]]:
    return [
        {
            "name": name,
            "joinphrase": " & " if n < len(names) else "",
            "artist": {"id": ident(name), "name": name, "sort-name": f"{name}, The", "aliases": []},
        }
        for n, name in enumerate(names, 1)
    ]


def release(title: str, *discs: list[str], **more: Any) -> dict[str, Any]:
    """A release as MusicBrainz's web service gives it: its discs' tracks, by their titles.
    ids: what the tracks' IDs are made of, where their titles are others now."""
    artists = _credit(more.get("artists") or ["Aldo"])
    known = more.get("ids") or discs
    media = []
    for position, tracks in enumerate(discs, 1):
        listed = []
        for n, name in enumerate(tracks, 1):
            key = f"{title} {position} {known[position - 1][n - 1]}"
            composed = more.get("composer")
            relations = []
            if composed:
                who = {"id": ident(composed), "name": composed, "sort-name": composed}
                work = {
                    "id": ident(f"{key} work"),
                    "title": name,
                    "relations": [{"target-type": "artist", "type": "composer", "artist": who}],
                }
                relations = [{"target-type": "work", "type": "performance", "work": work}]
            recording = {
                "id": ident(f"{key} recording"),
                "title": name,
                "length": 1000,
                "video": False,
                "disambiguation": "",
                "aliases": [],
                "isrcs": [],
                "artist-credit": artists,
                "relations": relations,
            }
            listed.append(
                {
                    "id": ident(f"{key} track"),
                    "number": str(n),
                    "position": n,
                    "title": name,
                    "length": 1000,
                    "artist-credit": artists,
                    "recording": recording,
                }
            )
        media.append(
            {
                "position": position,
                "format": "CD",
                "title": "",
                "track-count": len(tracks),
                "tracks": listed,
            }
        )
    label = {"id": ident("label"), "name": more.get("label") or "A Label"}
    return {
        "id": more.get("id") or ident(title),
        "title": title,
        "status": "Official",
        "disambiguation": "",
        "date": more.get("date") or "2001-02-03",
        "country": "XE",
        "barcode": "",
        "asin": None,
        "text-representation": {"language": "eng", "script": "Latn"},
        "artist-credit": artists,
        "aliases": [],
        "release-events": [],
        "release-group": {
            "id": ident(f"{title} group"),
            "title": title,
            "primary-type": "Album",
            "secondary-types": [],
            "first-release-date": more.get("first") or "2000-01-02",
            "disambiguation": "",
            "artist-credit": artists,
            "aliases": [],
        },
        "label-info": [{"catalog-number": "CAT-1", "label": label}],
        "media": media,
        "relations": [],
        "genres": [],
        "tags": [],
    }


class Changing(World):
    """covers: by release, a pattern and a size; releases: by the ID asked for, which may be
    one merged into another."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.known = {}

    def answer(self, url: str) -> tuple[int, str, bytes]:
        self.known = json.loads((self.folder / "world.json").read_text())
        return super().answer(url)

    def _coverartarchive_org(self, path: str, query: Mapping[str, str]) -> Any:
        found = super()._coverartarchive_org(path, query)
        if isinstance(found, bytes):
            return picture(*self.known["covers"][path.split("/")[2]])
        return found

    def _musicbrainz_org(self, path: str, query: Mapping[str, str]) -> Any:
        if query.get("query"):
            return {f"{path.rstrip('/').rpartition('/')[2]}s": []}  # no search finds anything
        if "/ws/2/release/" in path:
            return self.known["releases"].get(path.rpartition("/")[2])
        return super()._musicbrainz_org(path, query)


def _in_it(kind: str) -> Callable[[str, Mapping[str, Any], SlotClient], Any]:
    def unit(subject: str, params: Mapping[str, Any], slots: SlotClient) -> Any:
        from gexis_curator.worker import _load

        before.World = Changing  # type: ignore[misc]
        before._put_up()
        return _load(jobs.KINDS[kind])(subject, params, slots)

    return unit


edit, apply, match, tags = (_in_it(k) for k in ("edit", "apply", "match", "release-tags"))
KINDS = {
    **jobs.KINDS,
    **{kind: f"refreshed_for_tests:{kind}" for kind in ("edit", "apply", "match")},
    "release-tags": "refreshed_for_tests:tags",
}


def tell(**known: Any) -> None:
    """What the services know from here on; what isn't said stays."""
    path = Path(os.environ[WORLD]) / "world.json"
    now = json.loads(path.read_text()) if path.is_file() else {}
    now = {"covers": {}, "fanart_albums": [], "artists": {}, "releases": {}, "down": []} | now
    path.write_text(json.dumps(now | known))
