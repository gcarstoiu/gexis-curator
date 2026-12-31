# SPDX-License-Identifier: GPL-3.0-or-later
"""The albums credited to several artists, as the artists' pages need them for each artist (the
refresh sheet asked twice for each of 350), are worked out once while nothing they are made of
changes: the library's folders, where its albums are shown, what was written for them."""

from typing import Any

import pytest
from test_two_artists import DUETS, KITE, RELEASE, Client, client

from gexis_curator.artists import ARTISTS_KEY
from gexis_curator.proposals import MATCH_KEY

__all__ = ["client"]


async def test_the_albums_shown_are_worked_out_once_and_again_when_anything_changes(
    client: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, match = client.app[ARTISTS_KEY], client.app[MATCH_KEY]
    calls: list[int] = []
    real = service.places

    def counting(library: int) -> dict[str, str]:
        calls.append(library)
        return real(library)

    monkeypatch.setattr(service, "places", counting)

    def fresh() -> dict[str, Any]:
        service._shown.clear()
        return service.shown(1)

    first = service.shown(1)
    assert DUETS in first and first == service.shown(1) == fresh() and len(calls) == 2
    calls.clear()
    for _ in range(5):
        service.shown(1)
    assert calls == []
    # What was written for it changes.
    before = service.shown(1)
    service.artists.wrote(1, RELEASE, [{"mbid": KITE, "folder": DUETS, "file": "artist.jpg"}])
    assert service.shown(1) == fresh() and service.shown(1) != before
    # Who is shown with it.
    before = service.shown(1)
    service.artists.pick(1, RELEASE, KITE)
    assert service.shown(1) == fresh() and service.shown(1)[DUETS]["shown"] == KITE
    assert service.shown(1) != before
    # Where it is shown: the library's proposals and folders.
    before = service.shown(1)
    calls.clear()
    match.proposals.keep(1, DUETS, "working", [], None, {}, None)
    assert service.shown(1) == fresh() and calls
    # The library's folders.
    client.app[ARTISTS_KEY].libraries.touched(1)
    calls.clear()
    service.shown(1)
    assert calls == [1]
