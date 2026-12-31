# SPDX-License-Identifier: GPL-3.0-or-later
"""A folder is known as mixed by what AcoustID heard of its files, where its tags don't say."""

from typing import Any

import pytest

from gexis_curator import wider
from gexis_curator.loose import Asked


class Ask(Asked):
    """MusicBrainz's answers to which albums a recording is on, and how often it was asked."""

    def __init__(self, on: dict[str, list[str]]) -> None:
        self.on = on
        self.asked: list[tuple[str, int]] = []

    def albums(self, recording: str, pages: int = 20) -> dict[str, Any]:
        self.asked.append((recording, pages))
        return {g: {"group": g} for g in self.on.get(recording, [])}


def heard(count: int, kind: str = "r") -> dict[str, list[str]]:
    return {f"{n:02d}.mp3": [f"{kind}{n}"] for n in range(count)}


def albums_of(parts: list[tuple[str, int]], also: str | None = None) -> dict[str, list[str]]:
    """Recording r0, r1, ... in the albums named, that many each; each also on `also`."""
    out: dict[str, list[str]] = {}
    n = 0
    for album, many in parts:
        for _ in range(many):
            out[f"r{n}"] = [album, *([also] if also else [])]
            n += 1
    return out


def test_files_known_from_many_albums_are_a_mixed_folder() -> None:
    ask = Ask(albums_of([(f"g{n}", 1) for n in range(42)]))
    assert wider.mixed(ask, heard(42), 47, None)


def test_a_folder_most_of_whose_files_are_one_album_is_not_mixed_by_that() -> None:
    ask = Ask(albums_of([("one", 40), ("other", 2)]))
    assert not wider.mixed(ask, heard(42), 42, None)


def test_a_folder_of_which_the_sound_is_known_for_too_few_is_left_to_its_tags() -> None:
    ask = Ask(albums_of([(f"g{n}", 1) for n in range(20)]))
    assert not wider.mixed(ask, heard(20), 47, None)


def test_no_more_than_eight_files_are_asked_each_once_and_at_one_page() -> None:
    ask = Ask(albums_of([(f"g{n}", 1) for n in range(42)]))
    assert wider.mixed(ask, heard(42), 42, None)
    assert len(ask.asked) <= wider.SAMPLE and {pages for _, pages in ask.asked} == {1}
    assert len({r for r, _ in ask.asked}) == len(ask.asked)


def test_what_was_asked_before_is_not_asked_again() -> None:
    ask = Ask(albums_of([(f"g{n}", 1) for n in range(42)]))
    known = wider.Known(ask)
    wider.by_sound(known, heard(42))
    before = len(ask.asked)
    assert before and wider.mixed(known, heard(42), 42, None)
    mine = {r for r, _ in ask.asked[before:]}
    assert not mine & {r for r, _ in ask.asked[:before]}


def test_an_album_with_bonus_tracks_in_one_group_stays_one_album() -> None:
    # 14 of 21 files are on the standard release; every one is on the deluxe group.
    ask = Ask(albums_of([("standard", 14), ("bonus", 7)], also="deluxe"))
    on_best = {f"r{n}" for n in range(14)}
    assert not wider.mixed(ask, heard(21), 21, on_best)


def test_a_box_whose_group_holds_every_song_stays_what_it_is() -> None:
    ask = Ask(albums_of([(f"disc{n}", 6) for n in range(5)], also="box"))
    assert not wider.mixed(ask, heard(30), 30, {f"r{n}" for n in range(6)})


@pytest.mark.parametrize(("left", "mixed"), [(2, False), (3, False), (9, True)])
def test_a_release_that_explains_the_folder_only_in_part(left: int, mixed: bool) -> None:
    """24 files on the best release, and `left` more songs from many other albums: mixed from
    3 files that are a fifth of all or more (3 of 27 is a ninth)."""
    parts = [("album", 24), *((f"other{n}", 1) for n in range(left))]
    ask = Ask(albums_of(parts))
    on_best = {f"r{n}" for n in range(24)}
    assert wider.mixed(ask, heard(24 + left), 24 + left, on_best, "album") is mixed


def test_a_few_answers_are_too_few_to_say() -> None:
    ask = Ask(albums_of([("a", 1), ("b", 1)]))
    assert not wider.mixed(ask, heard(10), 10, None)


def test_the_look_up_of_a_folder_goes_by_its_sound_where_its_tags_say_one_album(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """47 files tagged as one album, 42 known to AcoustID, each from another album: not one
    album to review but a mixed folder, and MusicBrainz is asked for eight files only."""
    from beets.library import Item

    from gexis_curator import matching

    items = [
        Item(path=f"/none/{n:02d}.mp3".encode(), title=f"T{n}", artist="A", album="One")
        for n in range(47)
    ]
    recordings = matching.Heard({f"{n:02d}.mp3": [f"r{n}"] for n in range(42)})
    ask = Ask(albums_of([(f"g{n}", 1) for n in range(42)]))
    monkeypatch.setattr(matching, "setup", lambda *_: None)
    monkeypatch.setattr(matching, "_items", lambda *_: items)
    monkeypatch.setattr(matching, "_listened", lambda *_: recordings)
    monkeypatch.setattr(matching, "_musicbrainz", lambda _: ask)
    monkeypatch.setattr(matching._Folder, "found", lambda *_: [])
    monkeypatch.setattr(matching, "_wider", lambda *_: [])
    monkeypatch.setattr(matching, "_loose", lambda *_: {"loose": {"found": True}, "sorted": {}})
    given = {"root": "/none", "user_agent": "t", "threshold": 0.04, "template": "%title%"}
    found = matching.match_album("In", {**given, "acoustid": {"app": "a", "user": "u"}}, None)  # type: ignore[arg-type]
    assert found["state"] == "review" and found["loose"] == {"found": True}
    assert len(ask.asked) <= wider.SAMPLE
    # Where AcoustID wasn't asked, the tags are all there is: one album to review.
    again = matching.match_album("In", given, None)  # type: ignore[arg-type]
    assert again["state"] == "review" and "loose" not in again


def interleaved(counts: list[tuple[str, int]], first: str) -> dict[str, list[str]]:
    """Recording r0, r1, ... on these albums, that many each, so that the first one named owns
    the files wider.spread takes first: half of them."""
    total = sum(many for _, many in counts)
    taken = wider.spread([f"{n:02d}.mp3" for n in range(total)], wider.SAMPLE)
    mine = [int(name[:2]) for name in taken][: wider.SAMPLE // 2]
    others = [n for n in range(total) if n not in mine]
    owner: dict[int, str] = dict.fromkeys(mine, first)
    for album, many in counts:
        want = many - sum(1 for a in owner.values() if a == album)
        for n in others:
            if want and n not in owner:
                owner[n] = album
                want -= 1
    return {f"r{n}": [owner[n]] for n in range(total)}


def test_a_folder_the_first_files_fall_on_one_album_of_by_half_is_asked_for_more() -> None:
    """No release was found. 34 files: the best album holds 13 of them, so it is no album's but
    a mixed folder; the first 8 alone said one album."""
    ask = Ask(interleaved([("one", 13), ("two", 12), ("three", 9)], "one"))
    assert wider.mixed(ask, heard(34), 34, None)
    assert len(ask.asked) > wider.SAMPLE
    assert len({r for r, _ in ask.asked}) == len(ask.asked)
    assert {pages for _, pages in ask.asked} == {1}


def test_an_album_that_holds_half_of_all_the_files_is_the_one_to_offer() -> None:
    ask = Ask(interleaved([("one", 18), *((f"g{n}", 1) for n in range(16))], "one"))
    assert not wider.mixed(ask, heard(34), 34, None)
    # And where nearly all are, few more than the first two rounds are asked.
    ask = Ask(albums_of([("one", 40), ("other", 2)]))
    assert not wider.mixed(ask, heard(42), 42, None)
    assert len(ask.asked) <= 2 * wider.SAMPLE


def test_a_box_set_in_one_folder_with_another_album_is_mixed_where_no_album_holds_half() -> None:
    """23 files of which 13 are known: the box holds 5 of them, another album 4, the rest are
    single songs."""
    recordings = interleaved([("box", 5), ("album", 4), *((f"g{n}", 1) for n in range(4))], "box")
    known = {f"{n:02d}.mp3": [f"r{n}"] for n in range(13)}
    names = {**known, **{f"x{n}.mp3": [] for n in range(10)}}
    ask = Ask(recordings)
    assert wider.mixed(ask, names, 23, None)
    assert len(ask.asked) == 13
