# SPDX-License-Identifier: GPL-3.0-or-later
"""The worker's side, with what MusicBrainz and a disk really give."""

from typing import Any

import pytest
from test_loose_tracks import release

from gexis_curator import loose, wider


class Loose(dict[str, Any]):
    __hash__ = object.__hash__  # type: ignore[assignment]


class Ask:
    """Which albums each recording is on, as loose.Asked says."""

    def __init__(self, on: dict[str, list[dict[str, Any]]]) -> None:
        self.on = on

    def albums(self, recording: str) -> Any:
        return loose.groups_of(self.on[recording])

    def by_tags(self, _tags: Any) -> list[str]:
        return []


def sorted_out(on: dict[str, list[dict[str, Any]]], lookup: Any) -> dict[str, Any]:
    items = [Loose(name=f"{r}.mp3", title=r) for r in on]
    heard = {f"{r}.mp3": [r] for r in on}
    ask: Any = Ask(on)
    return loose.sorted_out(
        items, heard, ask, lookup, lambda _: {"changes": []}, lambda i: i["name"]
    )


def test_a_release_group_dated_without_a_year() -> None:
    """MusicBrainz writes a date whose year isn't known with question marks."""
    on = {"rec": [release("r", "g", "Winter Fair", date="????-12-30")]}
    assert sorted_out(on, lambda *_: None)["albums"]["g"]["year"] is None


@pytest.mark.parametrize("name", ["--2008", "--1999-GRP", "Music/--2008"])
def test_a_folder_named_by_dashes_and_a_year(name: str) -> None:
    assert len(wider.of_folder(name)) == 3


def test_a_thousand_files_of_one_title() -> None:
    """Chapters all called alike, on a release that has as many: each is put on a track."""
    from types import SimpleNamespace

    many = 1100
    tracks = [
        SimpleNamespace(track_id=f"t{n}", title="Chapter", medium=1, medium_index=n, index=n)
        for n in range(many)
    ]
    match = SimpleNamespace(mapping={}, extra_tracks=tracks)
    names = [f"{n}.mp3" for n in range(many)]
    items = {n: {"title": "Chapter"} for n in names}
    files: dict[str, Any] = {n: {"recordings": []} for n in names}
    assert len(loose._paired(match, names, items, files)) == many


def _paired_by_recursion(
    match: Any, names: list[str], items: dict[str, Any], files: dict[str, Any]
) -> dict[str, Any]:
    """loose._paired as it was written before the walk by hand: the reference to compare with."""
    every = [*match.mapping.values(), *match.extra_tracks]
    could: dict[str, list[Any]] = {}
    for name in names:
        heard = files[name]["recordings"]
        title = loose.plain(items[name].get("title"))
        called = {id(t) for t in every if title and loose.plain(t.title) == title}
        by_sound = [t for t in every if t.track_id in heard]
        by_sound.sort(key=lambda t: id(t) not in called)
        could[name] = by_sound or [t for t in every if id(t) in called]
    owner: dict[int, str] = {}

    def place(name: str, tried: set[int]) -> bool:
        for track in could[name]:
            if id(track) in tried:
                continue
            tried.add(id(track))
            if id(track) not in owner or place(owner[id(track)], tried):
                owner[id(track)] = name
                return True
        return False

    out: dict[str, Any] = {}
    for name in sorted(names, key=lambda n: len(could[n])):
        if could[name] and not place(name, set()):
            out[name] = could[name][0]
    by_id = {id(t): t for t in every}
    out |= {name: by_id[track] for track, name in owner.items()}
    return {name: out[name] for name in names if name in out}


def test_the_walk_by_hand_pairs_as_the_recursion_did() -> None:
    """Of many small random folders: the same file on the same track."""
    import random
    from types import SimpleNamespace

    rng = random.Random(7)
    for _ in range(400):
        many = rng.randint(1, 12)
        tracks = [
            SimpleNamespace(
                track_id=f"t{rng.randint(0, 6)}",
                title=rng.choice(["A", "B", "C", "D"]),
                medium=1,
                medium_index=n,
                index=n,
            )
            for n in range(many)
        ]
        match = SimpleNamespace(mapping={}, extra_tracks=tracks)
        names = [f"{n}.mp3" for n in range(rng.randint(1, 14))]
        items = {n: {"title": rng.choice(["A", "B", "C", "D", ""])} for n in names}
        files = {
            n: {"recordings": [f"t{rng.randint(0, 6)}" for _ in range(rng.randint(0, 3))]}
            for n in names
        }
        assert loose._paired(match, names, items, files) == _paired_by_recursion(
            match, names, items, files
        )
