# SPDX-License-Identifier: GPL-3.0-or-later
"""What the worker keeps of the releases it looked at, and of the files called as their tracks."""

from types import SimpleNamespace
from typing import Any

from test_piles import album

from gexis_curator import tracklists
from gexis_curator.loose import Limits


class Item(dict[str, Any]):
    __hash__ = object.__hash__  # type: ignore[assignment]

    def copy(self) -> Item:
        return Item(self)


class Match:
    """A release as beets reads it with some files: twelve tracks, none on a file yet."""

    def __init__(self) -> None:
        self.mapping: dict[Any, Any] = {}
        self.extra_tracks = [
            SimpleNamespace(
                track_id=f"rec{n}",
                title=f"Song {n}",
                artist="Duo",
                medium=1,
                medium_index=n + 1,
                index=n + 1,
                length=180.0,
            )
            for n in range(12)
        ]


class Stand:
    """Stand-ins for the look-up and the proposal; the look-ups counted."""

    def __init__(self, fail: bool = False) -> None:
        self.asked: list[str] = []
        self.fail = fail

    def lookup(self, _some: Any, release: str) -> Match:
        self.asked.append(release)
        if self.fail:
            raise RuntimeError("busy")
        return Match()

    @staticmethod
    def propose(match: Any) -> dict[str, Any]:
        said = [
            {
                "file": i["name"],
                "tags": [{"field": "title", "from": i.get("title"), "to": t.title}],
                "names": {"disc": t.medium, "track": t.medium_index},
            }
            for i, t in match.mapping.items()
        ]
        for item, track in match.mapping.items():
            item["title"] = track.title  # as beets gives a file a release's tags, in memory
        return {"changes": said}


def folder(there_are: int, *others: str) -> tuple[dict[str, Any], dict[str, Item]]:
    """An album of twelve tracks with these recognised, and these called as others of them."""
    found = album(12, there_are)
    found["unknown"] = sorted(others)
    items = {n: Item(name=n, title=f"Song {int(n[:2])}") for n in found["files"]}
    items |= {n: Item(name=n, length=180.0) for n in others}
    return found, items


def run(found: dict[str, Any], items: dict[str, Item], stand: Stand, seen: Any = None) -> Any:
    seen = {} if seen is None else seen
    look = tracklists.remembering(stand.lookup, seen)
    return tracklists.completed(found, items, seen, look, stand.propose, Limits())


def test_the_tracks_of_every_release_looked_up_are_kept() -> None:
    seen: dict[str, Any] = {}
    match = tracklists.remembering(Stand().lookup, seen)([], "r-one")
    assert match is not None
    assert [(t["disc"], t["track"], t["title"]) for t in seen["r-one"]][:2] == [
        (1, 1, "Song 0"),
        (1, 2, "Song 1"),
    ]
    assert set(seen["r-one"][0]) == {"disc", "track", "title", "artist", "recording", "length"}
    # What a file is on doesn't take its track out of the list.
    match.mapping = {Item(name="a"): match.extra_tracks.pop(0)}
    assert len(tracklists.tracks_of(match)) == 12


def test_the_files_called_as_tracks_are_changed_by_the_release_as_well() -> None:
    others = [f"{n + 1:02} Song {n}.mp3" for n in range(8, 12)]
    found, items = folder(8, *others)
    stand = Stand()
    out = run(found, items, stand)
    # One request for the album, one for the files called as its tracks.
    assert stand.asked == ["r-one", "r-one"]
    assert [t["title"] for t in out["lists"]["r-one"]] == [f"Song {n}" for n in range(12)]
    by = {c["file"]: c["names"]["track"] for c in out["changes"]["r-one"]}
    assert by == {**{f"{n:02}.mp3": n + 1 for n in range(8)}, **{o: int(o[:2]) for o in others}}


def test_nothing_more_is_asked_where_all_is_known() -> None:
    found, items = folder(8)
    stand = Stand()
    seen = {"r-one": tracklists.tracks_of(Match())}
    found["changes"]["r-one"] = [
        {"file": n, "names": {"disc": 1, "track": int(n[:2]) + 1}} for n in found["files"]
    ]
    out = run(found, items, stand, seen)
    assert (stand.asked, list(out["lists"])) == ([], ["r-one"])
    # The tracks of a release the album isn't suggested as are not kept.
    seen["r-else"] = seen["r-one"]
    assert list(run(found, items, stand, seen)["lists"]) == ["r-one"]


def test_a_look_up_that_fails_leaves_that_albums_list_out() -> None:
    others = ["09 Song 8.mp3"]
    found, items = folder(8, *others)
    out = run(found, items, Stand(fail=True))
    assert (out["lists"], out["changes"]) == ({}, {})


def test_an_album_of_one_file_is_kept_where_names_bring_it_to_the_profile() -> None:
    found, items = folder(1, "03 Song 2.mp3", "04 Song 3.mp3")
    seen = {"r-one": tracklists.tracks_of(Match())}
    stand = Stand()
    out = run(found, items, stand, seen)
    assert list(out["lists"]) == ["r-one"]
    assert stand.asked == ["r-one"]
    # With one called so, it is two files: fewer than the three the profile asks.
    found, items = folder(1, "03 Song 2.mp3")
    out = run(found, items, stand, seen)
    assert (out["lists"], out["changes"]) == ({}, {})
    # And with none of its tracks read, nothing is asked for it.
    found, items = folder(1, "03 Song 2.mp3", "04 Song 3.mp3")
    before = len(stand.asked)
    assert run(found, items, stand, {})["lists"] == {}
    assert len(stand.asked) == before


def test_what_a_release_changes_is_from_the_files_own_tags() -> None:
    """A second look-up took the first one's tags for the file's own, and nothing was written:
    the file had changed, it said."""
    found, items = folder(8, "09 Song 8.mp3")
    for item in items.values():
        item["title"] = "as it is"
    stand = Stand()
    first = {n: items[n] for n in found["files"]}
    assert run(found, items, stand)["called"] == {"r-one": ["09 Song 8.mp3"]}
    again = tracklists.completed(
        {**found, "changes": {}}, items, {}, stand.lookup, stand.propose, Limits()
    )
    assert {i["title"] for i in first.values()} == {"as it is"}
    said = {t["from"] for c in again["changes"].get("r-one", []) for t in c["tags"]}
    assert said <= {"as it is"}
