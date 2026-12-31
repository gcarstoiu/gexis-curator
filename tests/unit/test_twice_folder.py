# SPDX-License-Identifier: GPL-3.0-or-later
"""One album twice in one folder (two formats, a partial second set, other names, a third set),
with beets' own matching of files to tracks and a made-up release."""

import os
from pathlib import Path
from typing import Any

import pytest

from gexis_curator import matching

KINDS = {"mp3": "MP3", "flac": "FLAC", "ogg": "OGG"}


class Found:
    def __init__(self, candidates: list[Any]) -> None:
        self.candidates = candidates


@pytest.fixture
def beets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    os.environ["BEETSDIR"] = str(tmp_path / "beets")
    from beets.autotag.hooks import AlbumInfo, TrackInfo
    from beets.autotag.match import _add_candidate

    def album(rel: str, titles: list[str], *, discs: int = 1) -> AlbumInfo:
        per = len(titles) // discs
        tracks = [
            TrackInfo(
                title=t,
                track_id=f"{rel}-{i}",
                index=i + 1,
                medium=i // per + 1,
                medium_index=i % per + 1,
                length=1.0,
                artist="A",
            )
            for i, t in enumerate(titles)
        ]
        return AlbumInfo(
            tracks=tracks, album="Tide", album_id=rel, artist="A", year=2020, mediums=discs
        )

    releases: dict[str, AlbumInfo] = {}

    def tag_album(source: Any, search_ids: list[str] | None = None, **_: Any) -> Found:
        out: dict[Any, Any] = {}
        for rel, info in releases.items():
            if not search_ids or rel in search_ids:
                _add_candidate(source, out, info)
        return Found(list(out.values()))

    monkeypatch.setattr("beets.autotag.match.tag_album", tag_album)
    monkeypatch.setitem(matching._ready, "sources", [])
    return type("B", (), {"album": staticmethod(album), "releases": releases})


def items(tmp_path: Path, specs: list[tuple[str, str, int, int]]) -> list[Any]:
    """(file name, title, track, disc) of each file; its format is its extension's."""
    from beets.library import Item

    made = [
        Item(
            path=str(tmp_path / name).encode(),
            title=title,
            track=n,
            disc=disc,
            artist="A",
            albumartist="A",
            album="Tide",
            year=2020,
            length=1.0,
            format=KINDS[name.rsplit(".", 1)[1]],
        )
        for name, title, n, disc in specs
    ]
    for item, (name, *_) in zip(made, specs, strict=True):
        if "/" in name:
            item["curator_name"] = name
    return made


def run(files: list[Any]) -> dict[str, Any]:
    names = {matching._name(i): i for i in files}
    assert len(names) == len(files)
    params = {"template": "%albumartist%/%album%/%track% %title%", "threshold": 0.04}
    folder = matching._Folder(files, {}, "Tide")
    found = folder.found(None)
    assert found
    first = found[0]
    two = matching._two_albums(first, {}, params, "Tide", 0.04)
    return {"first": first, "two": two}


TITLES = [f"Song {c}" for c in "ABCDEFGHIJKL"]


def sets(
    kinds: list[str], have: dict[str, list[int]] | None = None, stem: Any = None
) -> list[tuple[str, str, int, int]]:
    """Files of each kind for the tracks listed (all 12 where none)."""
    out = []
    for kind in kinds:
        for n in (have or {}).get(kind) or range(1, 13):
            name = stem(n, kind) if stem else f"{n:02d}.{kind}"
            out.append((name, TITLES[n - 1], n, 1))
    return out


def parts_of(two: dict[str, Any] | None) -> list[list[str]] | None:
    return None if two is None else [sorted(p["files"]) for p in two["chosen"]["parts"]]


@pytest.mark.parametrize(
    "kinds", [["mp3", "flac"], ["flac", "mp3"], ["ogg", "flac"], ["mp3", "ogg"]]
)
def test_two_whole_sets_are_two_copies(tmp_path: Path, beets: Any, kinds: list[str]) -> None:
    beets.releases["r"] = beets.album("r", TITLES)
    got = run(items(tmp_path, sets(kinds)))
    order = sorted(kinds, key=lambda k: ["flac", "ogg", "mp3"].index(k))
    assert parts_of(got["two"]) == [[f"{n:02d}.{k}" for n in range(1, 13)] for k in order]


def test_a_partial_second_set_is_a_copy_filled_from_the_other(tmp_path: Path, beets: Any) -> None:
    beets.releases["r"] = beets.album("r", TITLES)
    got = run(items(tmp_path, sets(["flac", "mp3"], {"mp3": [1, 2, 3, 4, 5, 6]})))
    assert parts_of(got["two"]) is not None


def test_files_with_other_names_are_two_copies(tmp_path: Path, beets: Any) -> None:
    beets.releases["r"] = beets.album("r", TITLES)

    def stem(n: int, kind: str) -> str:
        return f"{n:02d} - {TITLES[n - 1]}.{kind}" if kind == "flac" else f"Tide-{n}.{kind}"

    got = run(items(tmp_path, sets(["flac", "mp3"], stem=stem)))
    assert parts_of(got["two"]) is not None
    assert {n.rsplit(".", 1)[1] for n in parts_of(got["two"])[0]} == {"flac"}  # type: ignore[index]


def test_a_second_set_in_disc_folders_is_two_copies(tmp_path: Path, beets: Any) -> None:
    beets.releases["r"] = beets.album("r", TITLES, discs=2)
    specs = [
        (f"CD{1 + (n > 6)}/{(n - 1) % 6 + 1:02d}.{k}", TITLES[n - 1], (n - 1) % 6 + 1, 1 + (n > 6))
        for k in ("flac", "mp3")
        for n in range(1, 13)
    ]
    got = run(items(tmp_path, specs))
    assert parts_of(got["two"]) is not None
    assert all(len({n.rsplit(".", 1)[1] for n in p}) == 1 for p in parts_of(got["two"]))  # type: ignore[union-attr]


def test_a_third_set_is_a_third_copy(tmp_path: Path, beets: Any) -> None:
    beets.releases["r"] = beets.album("r", TITLES)
    got = run(items(tmp_path, sets(["flac", "ogg", "mp3"])))
    parts = parts_of(got["two"]) or []
    assert parts[0] == [f"{n:02d}.flac" for n in range(1, 13)]
    assert sorted(parts[1:]) == [[f"{n:02d}.{k}" for n in range(1, 13)] for k in ("mp3", "ogg")]


@pytest.mark.parametrize("first,second", [("mp3", "flac"), ("flac", "mp3"), ("ogg", "flac")])
def test_one_track_twice_goes_to_the_better_file(
    tmp_path: Path, beets: Any, first: str, second: str
) -> None:
    beets.releases["r"] = beets.album("r", TITLES)
    specs = [*sets([first]), (f"05 b.{second}", TITLES[4], 5, 1)]
    got = run(items(tmp_path, specs))["first"]
    on = {matching._name(i): t.index for i, t in got.mapping.items()}
    best = "flac" if "flac" in (first, second) else first
    other = f"05 b.{second}" if best == first else f"05.{first}"
    assert (f"05.{first}" if best == first else f"05 b.{second}") in on
    assert [matching._name(i) for i in got.extra_items] == [other]


def test_an_album_with_two_versions_of_a_song_is_not_a_second_set(
    tmp_path: Path, beets: Any
) -> None:
    titles = [*TITLES[:5], "Song F (Live)", *TITLES[5:11], "Song F"]  # 13 tracks, one song twice
    beets.releases["r"] = beets.album("r", titles)
    specs = [(f"{n:02d}.flac", t, n, 1) for n, t in enumerate(titles, 1)]
    got = run(items(tmp_path, specs))
    assert got["two"] is None
    assert not got["first"].extra_items and not got["first"].extra_tracks


def test_a_partial_better_set_comes_after_the_whole_one(tmp_path: Path, beets: Any) -> None:
    beets.releases["r"] = beets.album("r", TITLES)
    got = run(items(tmp_path, sets(["flac", "mp3"], {"flac": [1, 2, 3, 4, 5, 6]})))
    assert parts_of(got["two"]) == [
        [f"{n:02d}.mp3" for n in range(1, 13)],
        [f"{n:02d}.flac" for n in range(1, 7)],
    ]


def test_a_partial_second_set_is_kept_as_it_is(tmp_path: Path, beets: Any) -> None:
    beets.releases["r"] = beets.album("r", TITLES)
    got = run(items(tmp_path, sets(["flac", "mp3"], {"mp3": [2, 5, 9]})))
    assert parts_of(got["two"]) == [
        [f"{n:02d}.flac" for n in range(1, 13)],
        ["02.mp3", "05.mp3", "09.mp3"],
    ]


def test_sets_that_complete_each_other_are_one_album(tmp_path: Path, beets: Any) -> None:
    beets.releases["r"] = beets.album("r", TITLES)
    got = run(
        items(
            tmp_path,
            sets(["flac", "mp3"], {"flac": [1, 2, 3, 4, 5, 6], "mp3": [7, 8, 9, 10, 11, 12]}),
        )
    )
    assert got["two"] is None and not got["first"].extra_items


def test_a_track_twice_is_told_as_a_second_copy_and_not_as_fitting_no_track(
    tmp_path: Path, beets: Any
) -> None:
    beets.releases["r"] = beets.album("r", TITLES)
    got = run(items(tmp_path, [*sets(["flac"]), ("05 b.mp3", TITLES[4], 5, 1)]))["first"]
    said = matching.describe(got, {})
    assert said["extra_files"] == ["05 b.mp3"] and said["copies"] == {"05 b.mp3": 5}
