# SPDX-License-Identifier: GPL-3.0-or-later
"""Every file of a mixed folder is in one place exactly."""

from collections import Counter
from typing import Any

from test_loose_tracks import looked_at, release
from test_piles import called, listed

from gexis_curator.loose import Limits
from gexis_curator.piles import Piles, piled, summed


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
