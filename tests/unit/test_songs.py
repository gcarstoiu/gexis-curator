# SPDX-License-Identifier: GPL-3.0-or-later
"""A song found by the names the user types, against MusicBrainz's answers (decision 0128)."""

from types import SimpleNamespace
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


def listed(rid: str, titles: list[str], status: str = "Official", **more: Any) -> dict[str, Any]:
    """A release as MusicBrainz lists an album's, each track by its title."""
    group = {"id": "g-1", "title": "Tide", "primary-type": "Album", "first-release-date": "1999-02"}
    tracks = [{"title": t, "recording": {"id": f"rec-{t}"}} for t in titles]
    return {
        **{"id": rid, "status": status, "date": "1999", "country": "XE", "release-group": group},
        "artist-credit": [{"name": "Duo", "artist": {"id": "a-1"}}],
        "media": [{"format": "CD", "track-count": len(tracks), "tracks": tracks}],
        **more,
    }


def came_out_in(
    monkeypatch: pytest.MonkeyPatch,
    releases: list[dict[str, Any]],
    *known: str,
    asked: list[dict[str, Any]] | None = None,
    **more: Any,
) -> dict[str, Any]:
    def as_listed(release: dict[str, Any]) -> Any:
        assert release["label-info"] == []  # beets reads it, though no label was asked for
        its = [t for m in release["media"] for t in m["tracks"]]
        made = [
            SimpleNamespace(
                **{"title": t["title"], "artist": "Duo", "track_id": t["recording"]["id"]},
                **{"medium": 1, "medium_index": n, "index": n, "length": 200.04 * n},
            )
            for n, t in enumerate(its, start=1)
        ]
        return SimpleNamespace(tracks=made)

    def get(_url: str, params: dict[str, Any], timeout: int) -> Any:
        assert params["release-group"] == "g-1"
        if asked is not None:
            asked.append(params)
        if "status" in params:
            there = [r for r in releases if r["status"].lower() == params["status"]]
        else:
            there = releases
        some = {"releases": there[params["offset"] :], "release-count": len(there)}
        return SimpleNamespace(status_code=200, json=lambda: some)

    ask = Asked("https://mb/", SimpleNamespace(get=get), RuntimeError)
    monkeypatch.setattr(matching, "setup", lambda *_a: None)
    monkeypatch.setattr(matching, "_musicbrainz", lambda _p: ask)
    monkeypatch.setattr(matching, "as_listed", as_listed)
    params = {"user_agent": "x", "musicbrainz": None, "group": "g-1", "known": list(known), **more}
    slots: Any = None
    return songs.versions("In", params, slots)


def test_an_albums_versions_are_its_official_releases_and_those_at_hand(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    two, three = ["Ebb", "Flow"], ["Ebb", "Flow", "Neap"]
    releases = [
        listed("r-1", two),
        listed("r-2", three, date="2009", disambiguation="deluxe"),
        listed("r-3", ["Bootleg"], status="Bootleg"),
        # Listed without its tracks, as a box of very many has them.
        listed("r-4", [], media=[{"format": "CD", "track-count": 600}]),
    ]
    found = came_out_in(monkeypatch, releases)
    assert found["album"] == {
        **{"title": "Tide", "artist": "Duo", "year": 1999, "kinds": [], "second": False}
    }
    assert [(v["id"], len(v["tracks"])) for v in found["versions"]] == [("r-1", 2), ("r-2", 3)]
    assert found["versions"][1]["releases"][0]["says"] == "deluxe"
    # One of the folder's songs is on the bootleg; and an album of nothing else.
    ids = [v["id"] for v in came_out_in(monkeypatch, releases, "r-3", unofficial=True)["versions"]]
    assert sorted(ids) == ["r-1", "r-2", "r-3"]
    assert [v["id"] for v in came_out_in(monkeypatch, releases[2:])["versions"]] == ["r-3"]
    for none in ([], releases[3:]):
        with pytest.raises(matching.Failed):
            came_out_in(monkeypatch, none)


def test_only_the_official_releases_are_asked_for_and_without_labels(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    releases = [listed("r-1", ["Ebb", "Flow"]), listed("r-3", ["Bootleg"], status="Bootleg")]
    asked: list[dict[str, Any]] = []
    found = came_out_in(monkeypatch, releases, asked=asked)
    assert [v["id"] for v in found["versions"]] == ["r-1"]
    assert [(p["status"], "labels" in p["inc"]) for p in asked] == [("official", False)]


def test_all_releases_are_asked_for_where_a_song_is_on_an_unofficial_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    releases = [listed("r-1", ["Ebb", "Flow"]), listed("r-3", ["Bootleg"], status="Bootleg")]
    asked: list[dict[str, Any]] = []
    found = came_out_in(monkeypatch, releases, "r-3", asked=asked, unofficial=True)
    assert sorted(v["id"] for v in found["versions"]) == ["r-1", "r-3"]
    assert ["status" in p for p in asked] == [False]


def test_where_none_is_official_all_are_asked_for(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[dict[str, Any]] = []
    found = came_out_in(monkeypatch, [listed("r-3", ["Bootleg"], status="Bootleg")], asked=asked)
    assert [v["id"] for v in found["versions"]] == ["r-3"]
    assert ["status" in p for p in asked] == [True, False]
