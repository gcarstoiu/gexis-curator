# SPDX-License-Identifier: GPL-3.0-or-later
"""Every file of a mixed folder is in one place exactly."""

from collections import Counter
from typing import Any

from test_loose_tracks import looked_at, release
from test_piles import called, listed, on_two_albums

from gexis_curator.loose import Limits
from gexis_curator.loose_rows import Folder
from gexis_curator.named import Own
from gexis_curator.piles import Piles, piled, summed
from gexis_curator.sorting import _opened


def places(piles: Piles) -> Counter[str]:
    out: Counter[str] = Counter()
    for row in piles.rows:
        out.update(row.names)
    parts = (piles.ready, piles.asis, piles.look, piles.twice, piles.already, piles.left)
    for part in parts:
        out.update(list(part))
    return out


def one_song_twice() -> dict[str, Any]:
    """One song of an album in two formats, whose tracks identifying read, as it reads those of
    any album two files are from."""
    one = release("r-one", "g-one", "One", tracks=10)
    files = {f"Dawn.{kind}": {"recordings": ["rec0"], "album": None} for kind in ("flac", "mp3")}
    found = looked_at(files, {"rec0": [one]})
    listed(found, "r-one", ["Dawn", *(f"Song {n}" for n in range(9))])
    return found


def test_the_second_file_of_a_song_on_its_way_that_an_album_in_library_lacks() -> None:
    """The user made the FLAC a single song and copies it now (on its way: None); a compilation
    in Library lacks the song, and gets the MP3. small_groups' build notes the MP3 as a second
    file though it only looks whether there is a group."""
    found = one_song_twice()
    missing = [{"recording": "rec0", "track": 4, "disc": 1, "title": "Dawn"}]
    about = {"folder": "Various/Hits", "release": "r-hits", "title": "Hits", "artist": "Various"}
    lacking = [{**about, "year": 2001, "missing": missing}]
    says = {"single": ["Dawn.flac"]}
    done = {"Dawn.flac": None}
    names = called(found)
    piles = piled(found, Limits(), ["Dawn.mp3"], says, {}, {}, lacking, done, names=names)
    assert places(piles) == {"Dawn.mp3": 1}, summed(found, piles)


def test_a_file_of_a_small_group_that_grew_is_offered_to_no_other() -> None:
    """A song its name brings to two others of an album makes them a group; other files of the
    folder that the user says are that album too lack those songs, and must not get them."""
    found, _ = on_two_albums("Duo - 02 - Song 1.mp3", mine=2)
    also = release("r-more", "g-more", "More", tracks=9)
    more = {f"More {n}.mp3": {"recordings": [f"more{n}"], "album": None} for n in range(4)}
    beside = looked_at(more, {f"more{n}": [also] for n in range(4)})
    found["files"] |= beside["files"]
    found["albums"] |= beside["albums"]
    says = {"groups": {"g-more": {"files": sorted(more), "kind": "album", "album": "g-own"}}}
    for file, title in (("01 Song 0.mp3", "Song 0"), ("03 Song 2.mp3", "Song 2")):
        found["files"][file]["title"] = title  # what its sound says it is, as its name does
    by_tags = {f: Own(artist="Duo", album="Own") for f in ("01 Song 0.mp3", "03 Song 2.mp3")}
    names = called(found, **by_tags)
    piles = piled(found, Limits(), sorted(found["files"]), says, {}, {}, names=names)
    assert "g-own" in {row.key for row in piles.rows}
    assert places(piles) == dict.fromkeys(found["files"], 1)


def test_a_group_for_an_album_in_library_lists_the_second_copies_too() -> None:
    """The row counts them as the group's; its screen has to say which they are."""
    found = one_song_twice()
    missing = [{"recording": "rec0", "track": 4, "disc": 1, "title": "Dawn"}]
    about = {"folder": "Various/Hits", "release": "r-hits", "title": "Hits", "artist": "Various"}
    piles = piled(
        found,
        Limits(),
        sorted(found["files"]),
        {},
        {},
        {},
        [{**about, "year": 2001, "missing": missing}],
    )
    [home] = piles.rows
    assert home.kind == "home"
    of = Folder({"detail": {}}, found, piles, {}, {}, [], set())
    shown = _opened(None, {}, of, home)  # type: ignore[arg-type]
    listed_ = [(t["file"], t["twice"]) for t in shown["tracks"]]
    assert sum(1 + len(twice) for _, twice in listed_) == shown["files"] == 2
    assert {listed_[0][0], *listed_[0][1]} == {"Dawn.flac", "Dawn.mp3"}
