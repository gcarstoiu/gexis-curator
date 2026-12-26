# SPDX-License-Identifier: GPL-3.0-or-later
"""MP3s written as ID3v2.3: what a change doesn't name stays as the file had it. Any write
dropped the names it is sorted by and made one genre of two (review of release candidate 31)."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import mutagen.id3 as id3
import pytest
from test_applying import AUDIO, Slots
from test_writing import png

from gexis_curator import applying, credits, matching, profiles, raw_tags, several


def song(path: Path, *frames: tuple[str, Any]) -> None:
    """An MP3 as Picard writes an ID3v2.3 tag, its several values null-separated."""
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(AUDIO / "silence.mp3", path)
    tags: Any = id3.ID3()  # type: ignore[no-untyped-call]
    for key, text in frames:
        name, _, desc = key.partition(":")
        more = {"desc": desc} if desc else {}
        tags.add(getattr(id3, name)(encoding=1, text=text, **more))
    tags.save(str(path), v2_version=3, v23_sep=None)


def held(path: Path) -> dict[str, list[str]]:
    tags: Any = id3.ID3(str(path), translate=False)  # type: ignore[no-untyped-call]
    assert tags.version[:2] == (2, 3)
    return {str(k): [str(v) for v in f.text] for k, f in tags.items() if hasattr(f, "text")}


FRAMES = (
    ("TIT2", ["Song"]),
    ("TPE1", ["The Made Ups"]),
    ("TALB", ["The Tide"]),
    ("TSOP", ["Made Ups, The"]),
    ("TSOA", ["Tide, The"]),
    ("TSOT", ["Song"]),
    ("TSST", ["First disc"]),
    ("TCON", ["Rock", "Indie Rock"]),
    ("TXXX:MOOD", ["Happy", "Party"]),
    ("TXXX:ARTISTS", ["Ann", "Bob"]),
    ("TXXX:OLD", ["x"]),
)
TITLE = [{"field": "title", "from": "Song", "to": "Songs"}]
LYRICS = [{"field": "lyrics", "from": None, "to": "la la"}]
CREDITS = [{"field": "conductors", "from": None, "to": ["Cy", "Di"]}]
GENRES = [{"field": "genre", "from": ["Rock", "Indie Rock"], "to": ["Rock", "Pop"]}]
SORT = [{"field": "artist_sort", "from": "Made Ups, The", "to": "Made Ups"}]


@pytest.mark.parametrize(
    ("tags", "more", "changed"),
    [
        ([], {"drop": ["TXXX:OLD"]}, {"TXXX:OLD": None}),
        ([], {"cover": True}, {}),
        (TITLE, {}, {"TIT2": ["Songs"]}),
        (LYRICS, {}, {}),
        (CREDITS, {}, {"TPE3": ["Cy/Di"]}),
        (GENRES, {}, {"TCON": ["Rock", "Pop"]}),
        (SORT, {}, {"TSOP": ["Made Ups"]}),
    ],
    ids=["clean up", "cover", "title", "lyrics", "credits", "genres", "sort name"],
)
def test_a_change_leaves_the_rest_as_it_was(
    tmp_path: Path, tags: Any, more: dict[str, Any], changed: dict[str, Any]
) -> None:
    path = tmp_path / "A" / "01.mp3"
    song(path, *FRAMES)
    was, data = held(path), path.read_bytes()
    cover = tmp_path / "cover.png"
    cover.write_bytes(png(500, 1))
    given = {
        "job": 1,
        "library": 1,
        "root": str(tmp_path),
        "target": str(tmp_path),
        "mode": "inplace",
        "changes": [{"file": "01.mp3", "tags": tags, "path": None, "drop": more.get("drop")}],
        "release": None,
        "id3v23": True,
        "cover_file": "cover.jpg",
        **({"cover_path": str(cover)} if more.get("cover") else {}),
    }
    slots = Slots()
    out = applying.apply_album("A", given, slots)  # type: ignore[arg-type]
    assert out["state"] == "applied", out
    now = held(path)
    assert {k: v for k, v in now.items() if k in was or k in changed} == {
        k: v for k, v in {**was, **changed}.items() if v is not None
    }
    records = [r | {"id": n} for n, r in sorted(slots.records.items(), reverse=True)]
    images = {k: v for r in records for k, v in (r.get("images") or {}).items()}
    assert {r["outcome"] for r in applying.undo_records(records, images)} == {"undone"}
    assert path.read_bytes() == data


def test_an_id3v24_tag_made_v23_keeps_its_sort_names_and_moods(tmp_path: Path) -> None:
    path = tmp_path / "01.mp3"
    shutil.copyfile(AUDIO / "silence.mp3", path)
    tags: Any = id3.ID3()  # type: ignore[no-untyped-call]
    for key, text in (*FRAMES[:8], ("TMOO", ["Happy", "Party"]), FRAMES[9]):
        name, _, desc = key.partition(":")
        tags.add(getattr(id3, name)(encoding=3, text=text, **({"desc": desc} if desc else {})))
    tags.save(str(path))
    applying._edit(TITLE, None, True)(path)
    now = held(path)
    assert now["TSOP"] == ["Made Ups, The"] and now["TCON"] == ["Rock", "Indie Rock"]
    assert now["TXXX:MOOD"] == ["Happy", "Party"] and "TMOO" not in now
    # Names are one, as every program writes them in ID3v2.3.
    assert now["TXXX:ARTISTS"] == ["Ann/Bob"]
    assert raw_tags.read(path, 3).keys() == now.keys()


def test_names_joined_in_id3v23_are_the_same_names() -> None:
    before = {f: None for f in (*matching.FIELDS, *matching.FILLED, *credits.FIELDS)}
    after = {**before, "artists": ["Ann", "Bob"], "conductors": ["Cy", "Di"], "composers": ["Ed"]}
    now = {**before, "artists": ["Ann/Bob"], "conductors": ["Cy/Di"], "composers": ["Ed"]}
    assert matching._tags(now, after, (), v23=True) == []
    assert {t["field"] for t in matching._tags(now, after)} == {"artists", "conductors"}
    other = {**now, "artists": ["Ann/Bo"]}
    assert [t["field"] for t in matching._tags(other, after, (), v23=True)] == ["artists"]
    credit = {
        "kind": "MP3",
        "artist": {"printed": "Ann & Bob", "values": ["Ann", "Bob"]},
        "albumartist": {"printed": "Ann & Bob", "values": ["Ann", "Bob"]},
        "now": {"artist": ["Ann/Bob"], "albumartist": ["Ann", "Bob"]},
    }
    forms = {f: {"id3v23": "values", "id3v24": "values"} for f in several.FIELDS}
    assert profiles.shape(credit, forms, v23=True) == []
    assert [t["field"] for t in profiles.shape(credit, forms, v23=False)] == ["artist"]
