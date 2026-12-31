# SPDX-License-Identifier: GPL-3.0-or-later
"""Album covers in the user's order of sources (Phase 15, decision 0044): the first source
that has one, each only with its key; fetched from that source's own servers when applied."""

import io
import itertools
import random
from typing import Any

import pytest

from gexis_curator import applying, artists, covering, matching
from gexis_curator.apply import _cover

GROUP = "1dc4c347-a1db-32aa-b14f-bc9cc507b843"


def jpeg(width: int, height: int = 0, shade: int = 90) -> bytes:
    import io

    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (width, height or width), (shade, 40, 200 - shade // 2)).save(out, "JPEG")
    return out.getvalue()


class Answer:
    def __init__(self, status: int, data: Any = None, content: bytes = b"") -> None:
        self.status_code, self._data, self.content = status, data, content

    def json(self) -> Any:
        return self._data


class Session:
    """Each address answers as the longest prefix of it that is known says; a list of answers is
    given one by one, the last one for ever."""

    def __init__(self, answers: dict[str, Answer | list[Answer]]) -> None:
        self.answers, self.asked = answers, []  # type: ignore[var-annotated]

    def get(self, url: str, headers: dict[str, str] | None = None, **_: Any) -> Answer:
        self.asked.append((url, dict(headers or {})))
        known = [p for p in self.answers if url.startswith(p)]
        if not known:
            return Answer(404)
        said = self.answers[max(known, key=len)]
        return (
            said.pop(0)
            if isinstance(said, list) and len(said) > 1
            else said[0]
            if isinstance(said, list)
            else said
        )


def candidate(source: str = "MusicBrainz") -> dict[str, Any]:
    return {"source": source, "release": "r1", "release_group": GROUP}


FANART = "https://webservice.fanart.tv/v3/music/albums/"
AUDIODB = "https://www.theaudiodb.com/api/v2/json/lookup/album_mb/"
CAA = "https://coverartarchive.org/"


def fanart(*covers: tuple[str, int]) -> Answer:
    listed = [
        {"url": f"https://assets.fanart.tv/{name}.jpg", "likes": str(likes)}
        for name, likes in covers
    ]
    return Answer(200, {"albums": {GROUP: {"albumcover": listed}}})


def archive(*fronts: str, front: bool = True) -> Answer:
    images = [
        {
            "front": front,
            "image": f"http://coverartarchive.org/{n}.jpg",
            "thumbnails": {"250": f"{CAA}{n}-250.jpg", "1200": f"{CAA}{n}-1200.jpg"},
        }
        for n in fronts
    ]
    return Answer(200, {"images": images})


@pytest.fixture
def services(monkeypatch: pytest.MonkeyPatch) -> Session:
    session = Session(
        {
            FANART: fanart(("a", 2), ("b", 9)),
            "https://assets.fanart.tv/": Answer(200, content=jpeg(800)),
            AUDIODB: Answer(
                200, {"lookup": [{"strAlbumThumb": "https://r2.theaudiodb.com/t.jpg"}]}
            ),
            "https://r2.theaudiodb.com/": Answer(200, content=jpeg(700)),
        }
    )
    monkeypatch.setattr(matching, "_session", lambda: session)
    return session


def test_the_first_source_in_the_order_that_has_a_cover(services: Session) -> None:
    keys = {"fanart": "F", "theaudiodb": "T"}
    params = {"cover_order": ["caa", "fanart", "theaudiodb"], "keys": keys}
    # The Cover Art Archive has none: fanart.tv's best-liked cover.
    got = covering.choose_cover(candidate(), params)
    assert got.cover == {
        "source": "fanart",
        "url": "https://assets.fanart.tv/b.jpg",
        "thumbnail": "https://assets.fanart.tv/b.jpg",
        "release": "r1",
    }
    assert got.data == jpeg(800)
    params = {"cover_order": ["theaudiodb", "fanart"], "keys": keys}
    assert covering.choose_cover(candidate(), params).cover["source"] == "theaudiodb"  # type: ignore[index]
    # Keys go in headers, never the address.
    assert all("F" not in url and "T" not in url.split("/")[-1] for url, _ in services.asked)
    assert (AUDIODB + GROUP, {"X-API-KEY": "T"}) in services.asked


def test_a_source_without_its_key_is_skipped(services: Session) -> None:
    services.answers[CAA] = [archive("front")]
    services.answers[CAA + "front-1200"] = Answer(404)
    services.answers[f"{CAA}front-1200.jpg"] = Answer(200, content=jpeg(900))
    params = {"cover_order": ["fanart", "caa"], "keys": {"fanart": None}}
    got = covering.choose_cover(candidate(), params).cover
    assert got is not None and got["source"] == "caa"
    # Whose front it is goes with it: the album may name no release of its own by then.
    assert got["release"] == "r1" and got["thumbnail"] == f"{CAA}front-250.jpg"
    assert not any(url.startswith(FANART) for url, _ in services.asked)
    # A Discogs release has no Cover Art Archive cover, but fanart.tv knows its release group.
    params = {"cover_order": ["caa", "fanart"], "keys": {"fanart": "F"}}
    assert covering.choose_cover(candidate("Discogs"), params).cover["source"] == "fanart"  # type: ignore[index]


def test_each_picture_is_looked_at_by_the_rules_and_the_next_one_taken(services: Session) -> None:
    services.answers[FANART] = fanart(("big", 9), ("odd", 5), ("small", 3))
    services.answers["https://assets.fanart.tv/big"] = Answer(200, content=jpeg(400))
    services.answers["https://assets.fanart.tv/odd"] = Answer(200, content=jpeg(1000, 800))
    services.answers["https://assets.fanart.tv/small"] = Answer(200, content=jpeg(600))
    got = covering.choose_cover(candidate(), {"cover_order": ["fanart"], "keys": {"fanart": "F"}})
    assert got.cover is not None and got.cover["url"].endswith("small.jpg")
    # Found, and not used, is said with each one's reason when nothing is used.
    services.answers["https://assets.fanart.tv/small"] = Answer(200, content=jpeg(480))
    got = covering.choose_cover(candidate(), {"cover_order": ["fanart"], "keys": {"fanart": "F"}})
    assert got.cover is None and got.outcome() == "unused"
    assert got.unused == [
        "fanart.tv: 400 px, too small",
        "fanart.tv: 1,000 × 800 px, not square",
        "fanart.tv: 480 px, too small",
    ]


def test_the_release_s_group_is_asked_only_for_one_that_is_larger_by_a_quarter(
    services: Session,
) -> None:
    services.answers[CAA + "release/r1"] = archive("own")
    services.answers[CAA + "release-group/" + GROUP] = archive("group")
    services.answers[f"{CAA}own-1200.jpg"] = Answer(200, content=jpeg(800))
    params = {"cover_order": ["caa"], "keys": {}}
    # 800 px on a side: its group's 850 is not a quarter more in area, but 1100 is.
    services.answers[f"{CAA}group-1200.jpg"] = Answer(200, content=jpeg(850))
    assert covering.choose_cover(candidate(), params).cover["url"] == f"{CAA}own-1200.jpg"  # type: ignore[index]
    services.answers[f"{CAA}group-1200.jpg"] = Answer(200, content=jpeg(1100))
    assert covering.choose_cover(candidate(), params).cover["url"] == f"{CAA}group-1200.jpg"  # type: ignore[index]
    # The release has 1,000 px: the group isn't asked.
    services.answers[f"{CAA}own-1200.jpg"] = Answer(200, content=jpeg(1000))
    services.asked.clear()
    assert covering.choose_cover(candidate(), params).cover["url"] == f"{CAA}own-1200.jpg"  # type: ignore[index]
    assert not any("release-group" in url for url, _ in services.asked)


def test_a_service_that_cant_be_asked_is_not_one_that_has_nothing(services: Session) -> None:
    keys = {"fanart": "F"}
    # Busy: asked once more, no more.
    services.answers[FANART] = Answer(503)
    got = covering.choose_cover(candidate(), {"cover_order": ["fanart"], "keys": keys})
    assert [url for url, _ in services.asked].count(FANART + GROUP) == 2
    assert got.outcome() == "away" and got.why() == "fanart.tv was busy. Ask again later."
    # Busy once, then it answers.
    services.answers[FANART] = [Answer(503), fanart(("a", 1))]
    assert covering.choose_cover(candidate(), {"cover_order": ["fanart"], "keys": keys}).cover
    # Its key refused: not asked again, and it says where to look.
    services.asked.clear()
    services.answers[FANART] = Answer(401)
    got = covering.choose_cover(candidate(), {"cover_order": ["fanart"], "keys": keys})
    assert len(services.asked) == 1
    assert got.why() == "fanart.tv refused its key. Check it in Settings → Services and keys."
    # With no cover there the next source is asked; with one there, it stops at the failure.
    services.answers[FANART] = Answer(503)
    params = {"cover_order": ["fanart", "theaudiodb"], "keys": {"fanart": "F", "theaudiodb": "T"}}
    assert covering.choose_cover(candidate(), params).cover["source"] == "theaudiodb"  # type: ignore[index]
    held = covering.choose_cover(candidate(), params, jpeg(500))
    assert held.cover is None and held.outcome() == "away"

    # What isn't there at all is a silent service: it couldn't be reached.
    def fails(*_a: Any, **_k: Any) -> None:
        raise OSError("down")

    monkey = services
    monkey.get = fails  # type: ignore[method-assign, assignment]
    said = covering.choose_cover(candidate(), params).why()
    assert said == (
        "fanart.tv couldn’t be reached. Ask again later. "
        "TheAudioDB couldn’t be reached. Ask again later."
    )


def test_the_picture_looked_at_is_kept_and_is_the_one_written(
    tmp_path: Any, services: Session
) -> None:
    got = covering.choose_cover(candidate(), {"cover_order": ["fanart"], "keys": {"fanart": "F"}})
    covering.stage(got, str(tmp_path / "staged"))
    assert got.cover is not None and got.cover["staged"]
    services.asked.clear()
    # Written from what was kept: nothing is asked again.
    assert applying.fetch_cover("r1", None, "ua", got.cover) == (got.data, "")  # type: ignore[arg-type]
    assert services.asked == []
    # What is kept is what its name says, or it is asked for again.
    from pathlib import Path

    Path(got.cover["staged"]).write_bytes(b"not it")
    data, _ = applying.fetch_cover("r1", None, "ua", got.cover)  # type: ignore[arg-type]
    assert data == jpeg(800) and [url for url, _ in services.asked] == [got.cover["url"]]


def test_a_cover_is_fetched_from_its_own_source(monkeypatch: pytest.MonkeyPatch) -> None:
    session = Session({"https://assets.fanart.tv/": Answer(200, content=b"cover bytes")})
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


def cover(seed: int, grey: bool = False) -> Any:
    """A made-up cover of some shapes and colours, or of greys that are nearly one."""
    from PIL import Image, ImageDraw, ImageFilter

    some = random.Random(seed)

    def colour() -> tuple[int, int, int]:
        if grey:
            shade = some.randrange(120, 136)
            return (shade, shade + some.randrange(3), shade + some.randrange(3))
        return (some.randrange(256), some.randrange(256), some.randrange(256))

    image = Image.new("RGB", (1200, 1200), colour())
    draw = ImageDraw.Draw(image)
    for _ in range(12):
        x, y = some.randrange(1000), some.randrange(1000)
        draw.rectangle((x, y, x + some.randrange(60, 700), y + some.randrange(60, 700)), colour())
    return image.filter(ImageFilter.GaussianBlur(3))


def saved(image: Any, side: int, quality: int) -> bytes:
    out = io.BytesIO()
    image.resize((side, side)).save(out, "JPEG", quality=quality)
    return out.getvalue()


@pytest.mark.parametrize("grey", [False, True])
def test_one_cover_is_known_however_it_was_saved(grey: bool) -> None:
    from gexis_curator import fresh

    for seed in range(20):
        image = cover(seed, grey)
        for side, quality in ((600, 60), (640, 95), (500, 80)):
            assert fresh.shows_the_same(saved(image, 600, 90), saved(image, side, quality)), seed
        # It takes its own place only where it is larger by a fifth or more.
        assert not fresh.takes_its_place(saved(image, 600, 90), saved(image, 640, 95))
        assert fresh.takes_its_place(saved(image, 600, 90), saved(image, 1200, 80))


def test_covers_are_told_apart_by_colour_as_well_as_by_brightness() -> None:
    """Two flat covers of the same size have the same light and shade; their colours differ."""
    from gexis_curator import fresh

    flat = [jpeg(900, shade=shade) for shade in (16, 230)]
    assert not fresh.shows_the_same(*flat) and fresh.takes_its_place(*flat)
    same = sum(
        fresh.shows_the_same(saved(cover(a), 600, 90), saved(cover(b), 600, 90))
        for a, b in itertools.combinations(range(20), 2)
    )
    assert same == 0
    # What can't be read is another picture.
    assert not fresh.shows_the_same(b"no picture", flat[0])
