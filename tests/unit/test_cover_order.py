# SPDX-License-Identifier: GPL-3.0-or-later
"""Album covers in the user's order of sources (Phase 15, decision 0044): the first source
that has one, each only with its key; fetched from that source's own servers when applied."""

from typing import Any

import pytest

from gexis_curator import applying, artists, matching
from gexis_curator.apply import _cover

GROUP = "1dc4c347-a1db-32aa-b14f-bc9cc507b843"


class Answer:
    def __init__(self, status: int, data: Any = None, content: bytes = b"") -> None:
        self.status_code, self._data, self.content = status, data, content

    def json(self) -> Any:
        return self._data


class Session:
    def __init__(self, answers: dict[str, Answer]) -> None:
        self.answers, self.asked = answers, []  # type: ignore[var-annotated]

    def get(self, url: str, headers: dict[str, str] | None = None, **_: Any) -> Answer:
        self.asked.append((url, dict(headers or {})))
        return next((a for p, a in self.answers.items() if url.startswith(p)), Answer(404))


def candidate(source: str = "MusicBrainz") -> dict[str, Any]:
    return {"source": source, "release": "r1", "release_group": GROUP}


@pytest.fixture
def services(monkeypatch: pytest.MonkeyPatch) -> Session:
    session = Session(
        {
            "https://webservice.fanart.tv/v3/music/albums/": Answer(
                200,
                {
                    "albums": {
                        GROUP: {
                            "albumcover": [
                                {"url": "https://assets.fanart.tv/a.jpg", "likes": "2"},
                                {"url": "https://assets.fanart.tv/b.jpg", "likes": "9"},
                            ]
                        }
                    }
                },
            ),
            "https://www.theaudiodb.com/api/v2/json/lookup/album_mb/": Answer(
                200, {"lookup": [{"strAlbumThumb": "https://r2.theaudiodb.com/t.jpg"}]}
            ),
        }
    )
    monkeypatch.setattr(matching, "_session", lambda: session)
    return session


def test_the_first_source_in_the_order_that_has_a_cover(
    services: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(matching, "front_cover", lambda _release: None)
    keys = {"fanart": "F", "theaudiodb": "T"}
    params = {"cover_order": ["caa", "fanart", "theaudiodb"], "keys": keys}
    # The Cover Art Archive has none: fanart.tv's best-liked cover.
    assert matching.choose_cover(candidate(), params) == {
        "source": "fanart",
        "url": "https://assets.fanart.tv/b.jpg",
        "thumbnail": "https://assets.fanart.tv/b.jpg",
    }
    params = {"cover_order": ["theaudiodb", "fanart"], "keys": keys}
    assert matching.choose_cover(candidate(), params)["source"] == "theaudiodb"  # type: ignore[index]
    # Keys go in headers, never the address.
    assert all("F" not in url and "T" not in url.split("/")[-1] for url, _ in services.asked)
    assert (
        "https://www.theaudiodb.com/api/v2/json/lookup/album_mb/" + GROUP,
        {"X-API-KEY": "T"},
    ) in services.asked


def test_a_source_without_its_key_is_skipped(
    services: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        matching,
        "front_cover",
        lambda _release: {"url": "https://coverartarchive.org/x", "thumbnail": "t"},
    )
    params = {"cover_order": ["fanart", "caa"], "keys": {"fanart": None}}
    assert matching.choose_cover(candidate(), params) == {
        "source": "caa",
        # Whose front it is goes with it: the album may name no release of its own by then.
        "release": candidate()["release"],
        "url": "https://coverartarchive.org/x",
        "thumbnail": "t",
    }
    assert services.asked == []
    # A Discogs release has no Cover Art Archive cover, but fanart.tv knows its release group.
    params = {"cover_order": ["caa", "fanart"], "keys": {"fanart": "F"}}
    assert matching.choose_cover(candidate("Discogs"), params)["source"] == "fanart"  # type: ignore[index]


def test_a_cover_is_fetched_from_its_own_source(monkeypatch: pytest.MonkeyPatch) -> None:
    session = Session({"https://assets.fanart.tv/": Answer(200, content=b"cover bytes")})
    monkeypatch.setattr(matching, "setup", lambda *_: None)
    monkeypatch.setattr(matching, "_session", lambda: session)
    monkeypatch.setattr(applying, "cover_rules", lambda _data: "")
    chosen = {"source": "fanart", "url": "https://assets.fanart.tv/b.jpg"}
    assert applying.fetch_cover("r1", None, "ua", chosen) == (b"cover bytes", "")  # type: ignore[arg-type]
    elsewhere = {"source": "fanart", "url": "https://example.org/b.jpg"}
    data, why = applying.fetch_cover("r1", None, "ua", elsewhere)  # type: ignore[arg-type]
    assert data is None and "own servers" in why
    assert [url for url, _ in session.asked] == ["https://assets.fanart.tv/b.jpg"]


def test_only_the_cover_art_archive_s_covers_follow_its_switch() -> None:
    caa, fanart = {"url": "u"}, {"source": "fanart", "url": "u"}
    assert _cover(caa, False) is None and _cover(caa, True) == caa
    assert _cover(fanart, False) == fanart and _cover(None, True) is None


def test_artist_pictures_come_only_from_the_services_image_hosts(tmp_path: Any) -> None:
    class Never:
        def get(self, *_: Any, **__: Any) -> None:
            raise AssertionError("asked a host it shouldn't")

    assert artists._stage(Never(), "https://192.168.1.10/x.jpg", tmp_path) is None
    assert artists._stage(Never(), "http://upload.wikimedia.org/x.jpg", tmp_path) is None
    assert artists._stage(Never(), "https://evil.example/fanart.tv.jpg", tmp_path) is None
