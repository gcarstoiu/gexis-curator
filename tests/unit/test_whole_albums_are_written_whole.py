# SPDX-License-Identifier: GPL-3.0-or-later
"""Random mixed folders through the real sorted_out, piled, the spec of the groups, the look-up of
their tags (changed) and arranged: every group that is said to be whole is written whole, or not
written at all and told so. Made-up releases only; nothing is asked of anyone."""

import random
from collections import Counter
from types import SimpleNamespace
from typing import Any

import pytest

from gexis_curator import came, laid
from gexis_curator.arranging import arranged
from gexis_curator.choosing import Choices, there
from gexis_curator.loose import Limits, changed, groups_of, sorted_out
from gexis_curator.piles import piled
from gexis_curator.sorting import SortService, _taken_up

TEMPLATE = "%albumartist%/%year% - %album%/%track% %title%"


class Item(dict[str, Any]):
    __hash__ = object.__hash__  # type: ignore[assignment]
    __eq__ = object.__eq__


def world(rng: random.Random, shared: bool, reorder: bool) -> dict[str, dict[str, Any]]:
    """Albums of several releases each, which may share recordings, and have bonus tracks."""
    pool = [f"rec{n}" for n in range(40)]
    rels: dict[str, dict[str, Any]] = {}
    for g in range(rng.randint(2, 5)):
        size = rng.randint(3, 7)
        base = rng.sample(pool, size) if shared else [f"g{g}rec{n}" for n in range(size)]
        for v in range(rng.randint(1, 3)):
            tracks = list(base)
            if v:
                if rng.random() < 0.5:
                    tracks = tracks[: rng.randint(3, size)]
                else:
                    tracks += [f"g{g}bonus{v}{n}" for n in range(rng.randint(1, 3))]
                if reorder and rng.random() < 0.5:
                    rng.shuffle(tracks)
            second = ("Compilation",) if g % 2 and shared else ()
            date = str(1990 + g + v * rng.randint(0, 3))
            rels[f"r{g}{v}"] = {
                "id": f"r{g}{v}",
                "group": f"g{g}",
                "title": f"Album {g}",
                "artist": f"Artist {g}",
                "second": second,
                "date": date,
                "media": rng.choice(["CD", "Vinyl", "Digital Media"]),
                "tracks": tracks,
            }
    return rels


def browse(rels: dict[str, dict[str, Any]], recording: str) -> list[dict[str, Any]]:
    return [
        {
            "id": r["id"],
            "status": "Official",
            "date": r["date"],
            "country": "XE",
            "artist-credit": [{"name": r["artist"], "artist": {"id": r["artist"]}}],
            "media": [{"track-count": len(r["tracks"]), "format": r["media"]}],
            "release-group": {
                "id": r["group"],
                "title": r["title"],
                "primary-type": "Album",
                "secondary-types": list(r["second"]),
                "first-release-date": r["date"],
            },
        }
        for r in rels.values()
        if recording in r["tracks"]
    ]


def run(seed: int, shared: bool, reorder: bool, opened: bool) -> tuple[int, list[str]]:
    """How many groups were whole, and what is wrong with how they are written."""
    rng = random.Random(seed)
    rels = world(rng, shared, reorder)
    heard: dict[str, list[str]] = {}
    items: list[Item] = []
    for r in rng.sample(sorted(rels), k=min(len(rels), rng.randint(2, 4))):
        for rec in rels[r]["tracks"]:
            name = f"{r}-{rec}.mp3"
            recs = [rec]
            if rng.random() < 0.25:
                recs.append(rng.choice([x for q in rels.values() for x in q["tracks"]]))
            if rng.random() < 0.3:
                rng.shuffle(recs)
            heard[name] = list(dict.fromkeys(recs))
            title = rng.choice([None, rels[r]["title"]])
            items.append(Item(name=name, title=f"T {rec}", artist=rels[r]["artist"], album=title))

    def lookup(_some: Any, rid: str) -> Any:
        r = rels[rid]
        tracks = [
            SimpleNamespace(track_id=x, title=f"T {x}", medium=1, medium_index=n, index=n)
            for n, x in enumerate(r["tracks"], 1)
        ]
        return SimpleNamespace(mapping={}, extra_tracks=tracks, rel=r)

    def propose(m: Any) -> dict[str, Any]:
        out = []
        for it, t in m.mapping.items():
            names = {"title": t.title, "artist": m.rel["artist"], "album": m.rel["title"]}
            names |= {"albumartist": m.rel["artist"], "track": t.index, "disc": 1}
            names |= {"year": m.rel["date"]}
            out.append({"file": it["name"], "tags": [], "path": None, "names": names})
        return {"changes": out}

    ask: Any = SimpleNamespace(
        albums=lambda rec: groups_of(browse(rels, rec)), by_tags=lambda i: []
    )
    found = sorted_out(items, heard, ask, lookup, propose, lambda i: i["name"])
    if opened:
        found["versions"] = {}
        for key in found["albums"]:
            of = [r for r in rels.values() if r["group"] == key]
            made = [
                {
                    "release": r["id"],
                    "official": True,
                    "date": r["date"],
                    "country": "XE",
                    "media": r["media"],
                    "says": "",
                    "tracks": [
                        {
                            "disc": 1,
                            "track": n,
                            "title": f"T {x}",
                            "artist": r["artist"],
                            "recording": x,
                        }
                        for n, x in enumerate(r["tracks"], 1)
                    ],
                }
                for r in of
            ]
            found["versions"][key] = {"album": {}, "versions": laid.versions(made)}
    piles = piled(found, Limits(), there(found), {}, {}, {})
    whole = [p for p in piles.rows if p.whole(found)]
    spec: dict[str, Any] = {
        "albums": [[p.release, p.files, p.pairs()] for p in whole],
        "singles": {},
    }
    spec["groups"] = [
        came.group(p.key, p.kind, None, None, p.files, p.tracks(found), True) for p in whole
    ]
    unbound: Any = None
    lacking = SortService._lacking(unbound, spec, found)
    pairs = SortService._pairs(unbound, spec)
    by_name = {i["name"]: i for i in items}
    answer = {
        "changes": {
            r: changed(
                {n: by_name[n] for n in names},
                {
                    n: {
                        "recordings": found["files"][n]["recordings"] if n in found["files"] else []
                    }
                    for n in names
                },
                r,
                lookup,
                propose,
                pairs.get(r),
            )
            for r, names in lacking.items()
        }
    }
    each = _taken_up(found, answer, lacking)
    albums, not_whole = SortService._on_tracks(unbound, each, spec)
    out = arranged(
        each,
        Choices([(r, fs) for r, fs, _ in albums], {}, [], {}),
        "x",
        "Mixed",
        TEMPLATE,
        {},
        False,
    )
    wrote = {c["file"] for c in out["changes"]}
    wrong: list[str] = []
    by_file = {c["file"]: c for c in out["changes"]}
    for part in out["loose"]["parts"]:
        spots = Counter(
            (by_file[f]["names"]["disc"], by_file[f]["names"]["track"]) for f in part["files"]
        )
        wrong += [f"two files of one part on track {k}" for k, n in spots.items() if n > 1]
    for p in whole:
        lost = [f for f in p.files if f not in wrote]
        if p.key in not_whole:
            wrong += [f"written though not whole: {f}" for f in p.files if f in wrote]
        elif lost:
            wrong.append(f"{len(lost)} files of {p.key} lost without a word")
    return len(whole), wrong


@pytest.mark.parametrize("shared", [False, True])
@pytest.mark.parametrize("reorder", [False, True])
@pytest.mark.parametrize("opened", [False, True])
def test_a_group_said_to_be_whole_is_written_whole_or_not_at_all(
    shared: bool, reorder: bool, opened: bool
) -> None:
    groups, wrong = 0, []
    for seed in range(250):
        n, bad = run(seed, shared, reorder, opened)
        groups += n
        wrong += [f"seed {seed}: {b}" for b in bad]
    assert groups > 100
    assert wrong[:5] == []
