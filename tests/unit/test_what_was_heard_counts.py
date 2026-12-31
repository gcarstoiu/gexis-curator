# SPDX-License-Identifier: GPL-3.0-or-later
"""A song of a mixed folder that AcoustID knows, or the user put on a track, counts as that song
whatever its title tag or its length say."""

import shutil
from pathlib import Path
from typing import Any

import pytest
from test_loose_tracks import release

from gexis_curator import loose, matching, songs

SILENCE = Path(__file__).parents[1] / "fixtures" / "free" / "silence" / "silence.mp3"
TITLES = ["Dawn", "Noon", "Evening Rain", "Night"]


class Ask:
    def albums(self, _recording: str) -> Any:
        return loose.groups_of([release("r-one", "g-one", "One", tracks=4)])

    def by_tags(self, _tags: Any) -> list[str]:
        return []


def four(folder: Path, off: float) -> tuple[list[Any], Any]:
    """Four files of an album, the third titled as another song and this much longer than its
    track; and the look-up of the release with them."""
    from beets.autotag.distance import Distance
    from beets.autotag.hooks import AlbumInfo, TrackInfo
    from beets.autotag.match import AlbumMatch
    from beets.library import Item

    items = []
    for n, title in enumerate(["Dawn", "Noon", "Kitchen Radio Blues", "Night"]):
        shutil.copyfile(SILENCE, folder / f"{n}.mp3")
        item = Item.from_path(str(folder / f"{n}.mp3"))
        item.update({"title": title, "artist": "Duo", "length": 200.0 + (off if n == 2 else 0)})
        items.append(item)
    tracks = [
        TrackInfo(title=t, track_id=f"rec{n}", index=n + 1, medium=1, medium_index=n + 1)
        for n, t in enumerate(TITLES)
    ]
    for track in tracks:
        track.update(length=200.0, artist="Duo")
    info = AlbumInfo(tracks=tracks, album="One", album_id="r-one", artist="Duo", mediums=1)

    def lookup(some: Any, _release: str) -> Any:
        return AlbumMatch(Distance(), info, dict(zip(some, tracks, strict=False)), [], [])

    return items, lookup


TEMPLATE = "%albumartist%/%album%/%track% %title%"


@pytest.mark.parametrize("off", [2.0, 8.0], ids=["as long", "8 seconds longer"])
def test_a_song_heard_with_another_title_in_its_tags_is_told_as_both(
    off: float, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Four songs of an album, all heard as its recordings (0.97); the third is tagged with another
    song's title, and is this much longer than MusicBrainz says, as another pressing's is. What
    its sound and its title say is to be told and either taken (sorting._song: against)."""
    monkeypatch.setenv("BEETSDIR", str(tmp_path / "beets"))
    items, lookup = four(tmp_path, off)
    heard = matching.Heard({}, {})
    for n in range(4):
        heard[f"{n}.mp3"] = known = matching.Known([f"rec{n}"])
        known.score = heard.scores[f"{n}.mp3"] = 0.97
    monkeypatch.setattr(matching, "_musicbrainz", lambda _p: Ask())
    monkeypatch.setattr(matching, "_release_with", lookup)
    params = {"template": TEMPLATE, "limits": None}
    found = matching._loose(items, heard, params, "Many")["sorted"]
    assert found["unknown"] == []
    assert found["files"]["2.mp3"]["against"] == "Kitchen Radio Blues"


@pytest.mark.parametrize("off", [2.0, 8.0], ids=["as long", "8 seconds longer"])
def test_a_file_the_user_put_on_a_track_goes_as_that(
    off: float, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A group opened, and the third file put on the third track by hand: "never one the user put
    on its track" (_strangers), which is told by the file's name. songs.tags gives it the pairs of
    every release, by the release.""" 
    monkeypatch.setenv("BEETSDIR", str(tmp_path / "beets"))
    items, lookup = four(tmp_path, off)
    named = {matching._name(i): i for i in items}
    monkeypatch.setattr(songs, "_ready", lambda *_: None)
    monkeypatch.setattr(songs, "_files", lambda _p, _s, names: {n: named[n] for n in names})
    monkeypatch.setattr(matching, "_release_with", lookup)
    params = {
        "template": TEMPLATE,
        "wanted": {"r-one": sorted(named)},
        "songs": {n: {"recordings": []} for n in named},
        "pairs": {"r-one": {f"{n}.mp3": [1, n + 1] for n in range(4)}},
    }
    slots: Any = None
    changes = songs.tags("Many", params, slots)["changes"]["r-one"]
    assert sorted(c["file"] for c in changes) == ["0.mp3", "1.mp3", "2.mp3", "3.mp3"]
