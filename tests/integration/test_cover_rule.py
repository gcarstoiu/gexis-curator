# SPDX-License-Identifier: GPL-3.0-or-later
"""Which cover an album keeps when the sources are asked again (decision 0131): whatever they
hold and whatever the album has, a second look straight after the first changes nothing, and
neither does a third. Made-up pictures; no service is asked."""

import random
from collections.abc import Iterator
from functools import cache
from pathlib import Path
from typing import Any

import pytest
from covers_for_tests import shot
from refreshed_for_tests import release, tell
from test_refresh import TIDE, album
from test_refresh_covers import (
    FANART_FIRST,
    FRESH,
    GROUP,
    RELEASE,
    Made,
    _set_up,
    _size,
    made,
)
from world_for_tests import ident

from gexis_curator import covering

__all__ = ["made"]
Offer = tuple[int, int] | None
SIZES = (300, 500, 700, 900, 1000, 1200, 1400)


@cache
def _shot(seed: int, size: int) -> bytes:
    return shot(seed, size)


def _table(rolled: random.Random) -> dict[str, list[Offer]]:
    """What each service lists: any of them may have nothing, a picture of another kind, or the
    same kind at another size."""

    def one() -> Offer:
        return None if rolled.random() < 0.3 else (rolled.randrange(1, 4), rolled.choice(SIZES))

    return {
        "release": [one()],
        "group": [one()],
        "fanart": [one() for _ in range(rolled.randrange(0, 4))],
        "audiodb": [one()],
    }


def _stand_in(monkeypatch: pytest.MonkeyPatch, table: dict[str, list[Offer]]) -> None:
    """The four lists and their pictures, as the services give them."""

    def listed(name: str) -> Iterator[tuple[list[str], str]]:
        for n, offer in enumerate(table[name]):
            if offer is not None:
                yield [f"https://coverartarchive.org/{name}/{n}/{offer[0]}/{offer[1]}"], ""

    monkeypatch.setattr(
        covering, "_caa", lambda kind, of: listed("release" if kind == "release" else "group")
    )
    monkeypatch.setattr(covering, "_fanart", lambda group, key: listed("fanart"))
    monkeypatch.setattr(covering, "_audiodb", lambda group, key: listed("audiodb"))
    monkeypatch.setattr(
        covering, "_picture", lambda source, url: _shot(*map(int, url.rsplit("/", 2)[-2:]))
    )


@pytest.mark.parametrize("seed", range(40))
def test_a_second_look_and_a_third_change_nothing(
    seed: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    rolled = random.Random(seed)
    album_ = {"release": "r", "release_group": "g"}
    for _ in range(25):
        table = _table(rolled)
        _stand_in(monkeypatch, table)
        order = rolled.sample(["caa", "fanart", "theaudiodb"], 3)
        params: dict[str, Any] = {
            "cover_order": order,
            "keys": {"fanart": "k", "theaudiodb": "k"},
        }
        there = (
            None if rolled.random() < 0.2 else _shot(rolled.randrange(1, 4), rolled.choice(SIZES))
        )
        taken = []
        for _look in range(3):
            choice = covering.choose_cover(album_, params, there)
            taken.append(choice.cover is not None)
            if choice.cover is not None:
                there = choice.data
        assert taken[1:] == [False, False], (table, order, taken)


def test_a_picture_that_shows_what_is_there_ends_the_looking(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The first source's differs and would take its place; the second's is the album's already:
    the first is taken once, and then the second is where it stops."""
    table: dict[str, list[Offer]] = {
        "release": [None],
        "group": [None],
        "fanart": [(2, 900)],
        "audiodb": [(1, 900)],
    }
    _stand_in(monkeypatch, table)
    params = {"cover_order": ["fanart", "theaudiodb"], "keys": {"fanart": "k", "theaudiodb": "k"}}
    first = covering.choose_cover({"release_group": "g"}, params, _shot(1, 900))
    assert first.cover is not None and first.cover["source"] == "fanart"
    second = covering.choose_cover({"release_group": "g"}, params, first.data)
    assert second.cover is None and second.outcome() == "same"


def test_the_group_takes_the_place_of_a_small_release_only_by_a_quarter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    params: dict[str, Any] = {"cover_order": ["caa"]}
    album_ = {"release": "r", "release_group": "g"}
    table: dict[str, list[Offer]] = {
        "release": [(1, 700)],
        "group": [(2, 760)],
        "fanart": [],
        "audiodb": [None],
    }
    _stand_in(monkeypatch, table)
    kept = covering.choose_cover(album_, params, None)
    assert kept.data == _shot(1, 700)
    table["group"] = [(2, 900)]
    assert covering.choose_cover(album_, params, None).data == _shot(2, 900)
    # With the release's there, the group's must be a quarter more than that too.
    assert covering.choose_cover(album_, params, _shot(1, 700)).outcome() == "same"


async def _again(curator: Any) -> dict[str, Any]:
    group = (
        await curator.post(
            "/api/libraries/1/refresh", {"of": "all", "kinds": ["covers"], "mine": False}
        )
    )["group"]
    await curator.idle()
    return dict(await (await curator.client.get(f"/api/libraries/1/refresh/{group}")).json())


async def test_three_refreshes_in_a_row_write_nothing_after_the_first(
    made: Made, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first source shows another picture of the same size, the second the one there: each
    run used to take the other's."""
    album(tmp_path / "music", "Tide", "Tide", TIDE, cover=shot(1, 700))
    tell(**FRESH)
    curator = await made()
    case = dict(
        order=FANART_FIRST,
        world=dict(covers={RELEASE: [1, 700]}, fanart={GROUP: [[[2, 700], 1]]}),
    )
    await _set_up(curator, tmp_path, case)
    runs = [await _again(curator)]
    pictures = [curator.tag("images")]
    snapshot = curator.snapshot()
    for _ in range(2):
        runs.append(await _again(curator))
        pictures.append(curator.tag("images"))
        assert curator.snapshot() == snapshot
    assert [r["kinds"][0]["new"] for r in runs] == [1, 0, 0]
    assert [r["kinds"][0]["same"] for r in runs] == [0, 1, 1]
    assert [_size(i[0].data) for i in pictures[-1]] == [700, 700]


@pytest.mark.parametrize(
    ("there", "offer", "by_hand", "writes"),
    [
        ((1, 1500), (2, 1200), False, False),  # a larger one stays
        ((1, 900), (1, 900), False, False),  # the same one stays
        ((1, 700), (2, 700), True, False),  # one chosen by hand stays
        ((1, 300), (2, 900), False, True),  # a smaller one is replaced
    ],
)
async def test_library_covers_never_makes_a_cover_worse(
    made: Made, tmp_path: Path, there: Offer, offer: Offer, by_hand: bool, writes: bool
) -> None:
    assert there and offer
    album(tmp_path / "music", "Tide", "Tide", TIDE, cover=None if by_hand else shot(*there))
    tell(**FRESH)
    curator = await made()
    await curator.identified("Tide")
    if by_hand:
        await curator.pick(shot(*there))
    tell(**{**FRESH, "covers": {RELEASE: list(offer)}})
    before = curator.snapshot()
    job = await curator.run("covers", "Tide", refresh=False)
    result = curator.result(job)
    if writes:
        assert result["state"] == "applied", result
        assert [_size(i[0].data) for i in curator.tag("images")] == [offer[1]] * 2
    else:
        assert (result["state"], result["reason"]) == ("nothing", "It has a cover already.")
        assert curator.snapshot() == before
        assert (curator.jobs.get(job) or {})["outcomes"] == {"nothing": 1}


async def test_what_a_refresh_says_of_albums_that_have_a_cover_of_their_own(
    made: Made, tmp_path: Path
) -> None:
    """One with its own cover and one without, each with something found and not used, are two
    things; and so are those with a cover and without where nothing is found."""
    root = tmp_path / "music"
    album(root, "Tide", "Tide", TIDE, cover=shot(1, 1500))
    album(root, "Neap", "Neap", ["One", "Two"])
    album(root, "Ebb", "Ebb", ["Three", "Four"], cover=shot(3, 900))
    releases = {ident(t): release(t, n) for t, n in (("Tide", TIDE), ("Neap", ["One", "Two"]))}
    releases[ident("Ebb")] = release("Ebb", ["Three", "Four"])
    tell(releases=releases, **FRESH)
    curator = await made()
    await curator.identified("Tide", "Neap", "Ebb")
    # Not square: it fails the rules, for the album with a cover and for the one without.
    wide = [1, 1000, 900]
    tell(releases=releases, **{**FRESH, "covers": {ident("Tide"): wide, ident("Neap"): wide}})
    run = await _again(curator)
    [kind] = run["kinds"]
    groups = {(g["state"], g["has"]): [a["title"] for a in g["albums"]] for g in kind["said"]}
    assert groups == {
        ("unused", True): ["Tide"],
        ("unused", False): ["Neap"],
        ("none", True): ["Ebb"],
    }, kind["said"]
    # Without any source having a cover for them, the same is said of albums with and without.
    tell(releases=releases, **FRESH)
    kind = (await _again(curator))["kinds"][0]
    groups = {(g["state"], g["has"]): sorted(a["title"] for a in g["albums"]) for g in kind["said"]}
    assert groups == {("none", True): ["Ebb", "Tide"], ("none", False): ["Neap"]}, kind["said"]
    assert (kind["new"], kind["same"], kind["kept"]) == (0, 0, 0), kind


async def test_an_album_whose_cover_was_chosen_by_hand_is_kept_alone(
    made: Made, tmp_path: Path
) -> None:
    album(tmp_path / "music", "Tide", "Tide", TIDE, cover=shot(1, 300))
    tell(**FRESH)
    curator = await made()
    await curator.identified("Tide")
    await curator.pick(shot(5, 400))
    tell(**{**FRESH, "covers": {RELEASE: [1, 900]}})
    run = await _again(curator)
    [kind] = run["kinds"]
    # Under "Yours, kept", and not also as found and not used.
    assert (kind["new"], kind["same"], kind["kept"]) == (0, 0, 1)
    assert (kind["said"], kind["failed"], len(run["kept"])) == ([], [], 1)
