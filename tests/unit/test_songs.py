# SPDX-License-Identifier: GPL-3.0-or-later
"""A song found by the names the user types, against MusicBrainz's answers (decision 0128)."""

from typing import Any

import pytest

from gexis_curator import matching, songs
from gexis_curator.loose import Asked

ARTIST = {"id": "a-1", "name": "Duo"}


def recording(rid: str, title: str = "Roads", artist: str = "Duo", **more: Any) -> dict[str, Any]:
    return {"id": rid, "title": title, "artist-credit": [{"name": artist}], **more}


def release(title: str, date: str, *second: str) -> dict[str, Any]:
    group = {"id": f"g-{title}", "title": title, "primary-type": "Album"}
    return {
        "id": f"r-{title}",
        "status": "Official",
        "release-group": {**group, "secondary-types": list(second), "first-release-date": date},
    }


class Service:
    """MusicBrainz: what it has by a search, of an artist, and the albums each recording is on."""

    def __init__(self, by_name: list[Any], of_artist: list[Any], on: dict[str, Any]) -> None:
        self.by_name, self.of_artist, self.on = by_name, of_artist, on
        self.asked: list[tuple[str, dict[str, Any]]] = []

    def get(self, url: str, params: dict[str, Any], timeout: int) -> Any:
        path = url.rsplit("/", 1)[-1]
        self.asked.append((path, params))
        if path == "release":
            some = self.on.get(params["recording"], [])
            answer: dict[str, Any] = {"releases": some, "release-count": len(some)}
        elif path == "artist":
            answer = {"artists": [ARTIST]}
        elif "query" in params:
            answer = {"recordings": self.by_name}
        else:
            at = params["offset"]
            some = self.of_artist[at : at + params["limit"]]
            answer = {"recordings": some, "recording-count": len(self.of_artist)}
        return type("A", (), {"status_code": 200, "json": lambda _self: answer})()


def found(
    monkeypatch: pytest.MonkeyPatch, service: Service, artist: str = "Duo", length: Any = None
) -> list[tuple[str, str, int | None]]:
    monkeypatch.setattr(matching, "setup", lambda *_a: None)
    monkeypatch.setattr(
        matching, "_musicbrainz", lambda _p: Asked("https://mb/", service, RuntimeError)
    )
    asked = {"title": "Roads", "artist": artist, "length": length}
    params = {"user_agent": "x", "musicbrainz": None, **asked}
    slots: Any = None
    shown = songs.search("In", params, slots)["songs"]
    return [(s["recording"], s["album"], s["year"]) for s in shown]


LIVE = recording("live", disambiguation="live, 1998", length=356000)
LATER = recording("later", length=304000, **{"first-release-date": "2009"})
FIRST = recording("first", length=305000, **{"first-release-date": "1994-08-22"})
OTHER = recording("other", title="Railways")
ON = {
    "live": [release("On stage", "1998", "Live")],
    "later": [release("Best of", "2009", "Compilation")],
    "first": [release("Best of", "2009", "Compilation"), release("Debut", "1994")],
}


def test_the_first_recording_comes_first_with_its_own_album(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = Service([LIVE, LATER, FIRST, OTHER, recording("nowhere")], [], ON)
    assert found(monkeypatch, service) == [
        ("first", "Debut", 1994),
        ("later", "Best of", 2009),
        ("live", "On stage", 1998),
    ]
    assert service.asked[0][1]["query"] == "recording:(roads) AND artist:(duo)"
    # A file as long as the live one is that.
    assert found(monkeypatch, service, length=354.2)[0][0] == "live"


def test_without_a_search_for_recordings_the_artists_are_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """As on a mirror that has no index of them."""
    many = [recording(f"x{n}", title=f"Song {n}") for n in range(130)]
    service = Service([], [*many, FIRST], ON)
    assert found(monkeypatch, service) == [("first", "Debut", 1994)]
    pages = [p["offset"] for path, p in service.asked if path == "recording" and "artist" in p]
    assert pages == [0, 100]
    # With no artist there is no one whose songs could be read.
    assert found(monkeypatch, Service([], [FIRST], ON), artist="") == []
