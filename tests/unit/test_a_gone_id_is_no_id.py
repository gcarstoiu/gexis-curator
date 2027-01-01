# SPDX-License-Identifier: GPL-3.0-or-later
"""A song whose only ID MusicBrainz doesn't have is known by its tags next."""

from types import SimpleNamespace
from typing import Any

import pytest
from test_loose_tracks import release

from gexis_curator import loose


class Loose(dict[str, Any]):
    __hash__ = object.__hash__  # type: ignore[assignment]


class Ask:
    """MusicBrainz has no such recording any more (or a mirror not yet): nothing for its ID; by
    its title and artist it has the song."""

    def albums(self, recording: str) -> Any:
        return loose.groups_of([release("r", "g", "One")] if recording == "rec" else [])

    def by_tags(self, tags: dict[str, Any]) -> list[str]:
        return ["rec"] if tags["title"] == "Dawn" else []


@pytest.mark.parametrize(
    ("tagged", "heard"), [("", []), ("gone", []), ("", ["gone"])], ids=["none", "tag", "sound"]
)
def test_a_song_whose_only_id_is_gone_is_known_by_its_title(tagged: str, heard: list[str]) -> None:
    item = Loose(name="a.mp3", title="Dawn", artist="Duo", mb_trackid=tagged)
    ask: Any = Ask()

    def propose(_match: Any) -> dict[str, Any]:
        return {"changes": [{"file": "a.mp3", "names": {"title": "Dawn"}, "tags": []}]}

    def lookup(*_: Any) -> Any:
        track = SimpleNamespace(track_id="rec", title="Dawn", medium=1, medium_index=1, index=1)
        return SimpleNamespace(mapping={}, extra_tracks=[track])

    found = loose.sorted_out([item], {"a.mp3": heard}, ask, lookup, propose, lambda i: i["name"])
    assert found["unknown"] == []
