# SPDX-License-Identifier: GPL-3.0-or-later
"""A stand-in for matching.match_album that reads what the files say, so that albums of any
name are matched to the folder their tags ask for. Run by a real worker process, which
imports it by its name."""

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from mediafile import MediaFile

from gexis_curator.slots import SlotClient


def by_tags(subject: str, params: Mapping[str, Any], _slots: SlotClient) -> dict[str, Any]:
    """Sure of the release the files name; each goes to Artist/Year - Album/ with its own name."""
    if params.get("leave"):
        return {"state": "left alone"}
    here = Path(params["root"]) / subject
    names = sorted(p.name for p in here.iterdir() if p.suffix in (".mp3", ".flac"))
    first = MediaFile(str(here / names[0]))
    # The release, and its edition, are in the comment of a file that isn't identified yet.
    release, _, edition = str(first.comments or first.mb_albumid).partition("|")
    said = {"mb_albumid": release, "albumdisambig": edition}
    tags = [{"field": f, "from": None, "to": to} for f, to in said.items() if to]
    to = f"{first.albumartist}/{first.year} - {first.album}"
    changes = [
        {"file": n, "tags": tags, "path": {"from": f"{subject}/{n}", "to": f"{to}/{n}"}}
        for n in names
    ]
    found = {
        "release": release,
        "title": str(first.album),
        "artist": str(first.albumartist),
        "year": first.year,
        "distance": 0.01,
        "acoustid": {"files": 1, "agree": 1},
        "files": [{"file": n, "track": number} for number, n in enumerate(names, 1)],
    }
    return {
        "acoustid": False,
        "files": len(names),
        "recordings": 0,
        "state": "sure",
        "candidates": [found],
        "chosen": {"release": release, "cover": None, "changes": changes},
    }


def pick_by_release(subject: str, params: Mapping[str, Any], _slots: SlotClient) -> dict[str, Any]:
    """Stands in for matching.pick: the release asked for, called Picked, for all the files."""
    here = Path(params["root"]) / subject
    names = sorted(p.name for p in here.iterdir() if p.suffix in (".mp3", ".flac"))
    release = str(params["release"])
    tags = [{"field": "mb_albumid", "from": None, "to": release}]
    changes = [
        {
            "file": n,
            "tags": tags,
            "path": {"from": f"{subject}/{n}", "to": f"Band/2001 - Picked/{n}"},
        }
        for n in names
    ]
    candidate = {
        "release": release,
        "title": "Picked",
        "artist": "Band",
        "year": 2001,
        "distance": 0.2,
        "acoustid": {"files": 1, "agree": 1},
    }
    chosen = {"release": release, "cover": None, "changes": changes}
    return {"state": "picked", "candidate": candidate, "chosen": chosen}
