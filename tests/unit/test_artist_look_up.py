# SPDX-License-Identifier: GPL-3.0-or-later
"""Looking an artist up (Phase 15): each topic from the first source in the user's order that
has something, credits kept, keys only in headers, against a stand-in for the services."""

from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import pytest

from gexis_curator import artists, matching
from gexis_curator.checks import describe

MBID = "b10bbbfc-cf9e-42e0-be17-e2c3e1d2600d"
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 200


class Answer:
    def __init__(
        self, status: int = 200, data: Any = None, body: bytes = b"", kind: str = "application/json"
    ) -> None:
        self.status_code = status
        self._data = data
        self._body = body
        self.headers = {"Content-Type": kind}

    def json(self) -> Any:
        if self._data is None:
            raise ValueError("not JSON")
        return self._data

    def iter_content(self, _size: int) -> Any:
        yield self._body


class Services:
    """Answers by host and path, as each service did on 16 December 2026."""

    def __init__(self, answers: dict[str, Answer]) -> None:
        self.answers = answers
        self.asked: list[tuple[str, dict[str, Any], dict[str, str]]] = []

    def get(
        self,
        url: str,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        **_: Any,
    ) -> Answer:
        self.asked.append((url, dict(params or {}), dict(headers or {})))
        key = url
        if params and "titles" in params:
            key = f"{url}#{params['titles']}"
        for prefix, answer in self.answers.items():
            if key.startswith(prefix):
                return answer
        return Answer(404, {})


def musicbrainz(image: bool = True) -> Answer:
    relations = [{"type": "wikidata", "url": {"resource": "https://www.wikidata.org/wiki/Q1299"}}]
    if image:
        relations.append(
            {
                "type": "image",
                "url": {"resource": "https://commons.wikimedia.org/wiki/File:Band_Photo.jpg"},
            }
        )
    return Answer(
        200,
        {
            "name": "The Band",
            "sort-name": "Band, The",
            "type": "Group",
            "area": {"name": "United Kingdom"},
            "life-span": {"begin": "1960", "end": "1970"},
            "relations": relations,
        },
    )


WIKIDATA = Answer(
    200,
    {
        "entities": {
            "Q1299": {
                "claims": {"P18": [{"mainsnak": {"datavalue": {"value": "Second Photo.jpg"}}}]},
                "sitelinks": {"enwiki": {"title": "The Band"}},
            }
        }
    },
)
WIKIPEDIA = Answer(
    200,
    {
        "type": "standard",
        "extract": "The Band were a made-up group.",
        "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/The_Band"}},
    },
)


def commons(file: str) -> Answer:
    return Answer(
        200,
        {
            "query": {
                "pages": {
                    "1": {
                        "imageinfo": [
                            {
                                "mime": "image/jpeg",
                                "url": "https://upload.wikimedia.org/full.jpg",
                                "thumburl": f"https://upload.wikimedia.org/thumb/{file}",
                                "thumbwidth": 1000,
                                "thumbheight": 800,
                                "descriptionurl": f"https://commons.wikimedia.org/wiki/File:{file}",
                                "extmetadata": {
                                    "Artist": {"value": "<a href='x'>A. Photographer</a>"},
                                    "LicenseShortName": {"value": "CC BY-SA 4.0"},
                                },
                            }
                        ]
                    }
                }
            }
        },
    )


def run(
    services: Services,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    order: dict[str, list[str]],
    keys: dict[str, str | None],
) -> dict[str, Any]:
    monkeypatch.setattr(matching, "_session", lambda: services)
    monkeypatch.setattr(matching, "install_hook", lambda *_: None)
    params = {
        "user_agent": "test",
        "staging": str(tmp_path / "staging"),
        "order": order,
        "keys": keys,
    }
    return artists.look_up(MBID, params, None)  # type: ignore[arg-type]


def test_each_topic_from_the_first_source_that_has_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    services = Services(
        {
            f"https://musicbrainz.org/ws/2/artist/{MBID}": musicbrainz(),
            "https://www.wikidata.org/": WIKIDATA,
            "https://en.wikipedia.org/": WIKIPEDIA,
            # fanart.tv has a background but no portrait; TheAudioDB has a portrait.
            f"https://webservice.fanart.tv/v3/music/{MBID}": Answer(
                200,
                {"artistbackground": [{"url": "https://assets.fanart.tv/bg.jpg", "likes": "3"}]},
            ),
            "https://assets.fanart.tv/": Answer(200, body=JPEG, kind="image/jpeg"),
            "https://www.theaudiodb.com/api/v2/json/lookup/artist_mb/": Answer(
                200,
                {
                    "lookup": [
                        {
                            "idArtist": "111",
                            "strArtistThumb": "https://r2.theaudiodb.com/thumb.jpg",
                            "strBiography": "From TheAudioDB.",
                        }
                    ]
                },
            ),
            "https://r2.theaudiodb.com/": Answer(200, body=JPEG, kind="image/jpeg"),
        }
    )
    found = run(
        services,
        tmp_path,
        monkeypatch,
        {
            "picture": ["fanart", "theaudiodb", "commons"],
            "background": ["fanart", "theaudiodb"],
            "biography": ["wikipedia", "theaudiodb"],
        },
        {"fanart": "FANARTKEY", "theaudiodb": "ADBKEY"},
    )
    assert found["state"] == "found"
    assert (found["picture"]["source"], found["picture"]["page"]) == (
        "TheAudioDB",
        "https://www.theaudiodb.com/artist/111",
    )
    assert found["background"]["source"] == "fanart.tv"
    assert found["bio"] == {
        "text": "The Band were a made-up group.",
        "source": "Wikipedia",
        "page": "https://en.wikipedia.org/wiki/The_Band",
        "licence": "CC BY-SA 4.0",
    }
    assert found["facts"]["type"] == "Group" and found["facts"]["area"] == "United Kingdom"
    staged = tmp_path / "staging" / found["picture"]["staged"]
    assert staged.read_bytes() == JPEG
    # Commons wasn't needed, so it wasn't asked. Keys went in headers only.
    assert not any("commons.wikimedia.org" in url for url, _, _ in services.asked)
    for url, params, _headers in services.asked:
        assert "FANARTKEY" not in url + str(params) and "ADBKEY" not in url + str(params)
    sent = {url.split("/")[2]: headers for url, _, headers in services.asked}
    assert sent["webservice.fanart.tv"] == {"api-key": "FANARTKEY"}
    assert sent["www.theaudiodb.com"] == {"X-API-KEY": "ADBKEY"}


def test_the_order_decides_and_commons_keeps_its_credit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    services = Services(
        {
            f"https://musicbrainz.org/ws/2/artist/{MBID}": musicbrainz(),
            "https://www.wikidata.org/": WIKIDATA,
            "https://en.wikipedia.org/": WIKIPEDIA,
            "https://commons.wikimedia.org/w/api.php#File:Band Photo.jpg": commons(
                "Band Photo.jpg"
            ),
            "https://upload.wikimedia.org/": Answer(200, body=JPEG, kind="image/jpeg"),
            "https://www.theaudiodb.com/": Answer(
                200, {"lookup": [{"strBiography": "From TheAudioDB."}]}
            ),
        }
    )
    found = run(
        services,
        tmp_path,
        monkeypatch,
        # Commons first for the picture, TheAudioDB first for the biography.
        {"picture": ["commons"], "background": [], "biography": ["theaudiodb", "wikipedia"]},
        {"fanart": None, "theaudiodb": "ADBKEY"},
    )
    assert found["picture"]["source"] == "Wikimedia Commons"
    assert (found["picture"]["author"], found["picture"]["licence"]) == (
        "A. Photographer",
        "CC BY-SA 4.0",
    )
    assert found["picture"]["page"] == "https://commons.wikimedia.org/wiki/File:Band Photo.jpg"
    assert found["bio"]["source"] == "TheAudioDB" and "background" not in found
    assert not any("fanart" in url for url, _, _ in services.asked)


def test_a_source_that_cant_be_asked_is_passed_over(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    answers = {
        f"https://musicbrainz.org/ws/2/artist/{MBID}": musicbrainz(image=False),
        "https://www.wikidata.org/": WIKIDATA,
        "https://en.wikipedia.org/": WIKIPEDIA,
        "https://webservice.fanart.tv/": Answer(502, None),
    }
    found = run(
        Services(answers),
        tmp_path,
        monkeypatch,
        {"picture": ["fanart"], "background": [], "biography": ["wikipedia"]},
        {"fanart": "K", "theaudiodb": None},
    )
    assert found["state"] == "found" and "picture" not in found
    assert found["errors"] == ["webservice.fanart.tv answered HTTP 502"]
    # With nothing found and a source that couldn't be asked, the artist is tried again.
    answers["https://en.wikipedia.org/"] = Answer(503, None)
    with pytest.raises(artists.Failed, match="HTTP 502"):
        run(
            Services(answers),
            tmp_path,
            monkeypatch,
            {"picture": ["fanart"], "background": [], "biography": ["wikipedia"]},
            {"fanart": "K", "theaudiodb": None},
        )


def test_a_picture_that_breaks_off_is_passed_over(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Cut(Answer):
        def iter_content(self, _size: int) -> Any:
            yield JPEG
            raise ConnectionError("cut short")

    answers = {
        f"https://musicbrainz.org/ws/2/artist/{MBID}": musicbrainz(),
        f"https://webservice.fanart.tv/v3/music/{MBID}": Answer(
            200, {"artistthumb": [{"url": "https://assets.fanart.tv/a.jpg", "likes": "3"}]}
        ),
        "https://assets.fanart.tv/": Cut(200, kind="image/jpeg"),
        "https://www.wikidata.org/": WIKIDATA,
        "https://en.wikipedia.org/": WIKIPEDIA,
        f"{artists.COMMONS}#File:Band Photo.jpg": commons("Band_Photo.jpg"),
        "https://upload.wikimedia.org/": Answer(200, body=JPEG, kind="image/jpeg"),
    }
    order = {"picture": ["fanart", "commons"], "background": [], "biography": ["wikipedia"]}
    keys: dict[str, str | None] = {"fanart": "K"}
    found = run(Services(answers), tmp_path, monkeypatch, order, keys)
    # The next source's picture, and the biography.
    assert found["picture"]["source"] == "Wikimedia Commons" and found["bio"]
    assert found["errors"] == ["assets.fanart.tv broke off its picture (ConnectionError)"]
    found = run(Services(answers), tmp_path, monkeypatch, {**order, "picture": ["fanart"]}, keys)
    assert found["state"] == "found" and "picture" not in found and found["bio"]
    # Without a picture so, the artist is looked up again by the next run.
    row = {"has": [artists.NFO], "folder": "Band", "state": "written", "detail": found}
    assert artists.wanted_of([row]) == [row]
    done = {**row, "detail": {k: v for k, v in found.items() if k != "errors"}}
    assert artists.wanted_of([done]) == []


def test_the_biography_file_opens_whatever_the_text_holds() -> None:
    text = "Made\x0b up\x00 & <tested>,\nwith \ud800 \uffff accents \u00e9."
    made = artists.nfo({"facts": {"name": "Band"}, "bio": {"text": text, "source": "W"}}, MBID)
    read = ElementTree.fromstring(made.encode())
    said = read.findtext("biography")
    assert said == "Made up & <tested>,\nwith   accents \u00e9.\n\nBiography: W"


def test_a_background_found_alone_waits_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """George, decision 0064: an artist with only a background found isn't left out."""
    services = Services(
        {
            f"https://musicbrainz.org/ws/2/artist/{MBID}": musicbrainz(image=False),
            f"https://webservice.fanart.tv/v3/music/{MBID}": Answer(
                200,
                {"artistbackground": [{"url": "https://assets.fanart.tv/bg.jpg", "likes": "3"}]},
            ),
            "https://assets.fanart.tv/": Answer(200, body=JPEG, kind="image/jpeg"),
        }
    )
    found = run(
        services,
        tmp_path,
        monkeypatch,
        {"picture": ["fanart"], "background": ["fanart"], "biography": []},
        {"fanart": "FANARTKEY"},
    )
    assert found["state"] == "found"
    assert found["background"]["source"] == "fanart.tv"
    assert "picture" not in found and "bio" not in found


def test_an_unknown_artist_has_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    found = run(
        Services({}),
        tmp_path,
        monkeypatch,
        {"picture": ["commons"], "background": [], "biography": ["wikipedia"]},
        {},
    )
    assert found == {"state": "nothing", "reason": "MusicBrainz doesn't know this artist"}


def credited(folder: str, files: list[dict[str, Any]]) -> dict[str, Any]:
    """An album as its summary keeps whom it credits and the release it names."""
    kept = describe({"folder": folder, "files": files})
    return {"folder": folder, "credits": kept["credits"], "release": kept["release"]}


def album(folder: str, mbid: str, artist: str) -> dict[str, Any]:
    return credited(folder, [{"tags": {"mb_albumartistid": mbid, "albumartist": artist}}])


def test_an_artist_s_folder_holds_its_albums_and_no_one_else_s() -> None:
    found = artists.album_artists(
        [
            album("Band/2001 - One", "a", "Band"),
            album("Band/2003 - Two", "a", "Band"),
            album("Various/Mix", "b", "Singer"),
            album("Various/Other", "c", "Duo"),
            album("Loose Album", "d", "Solo"),
            album("Spread/A", "e", "Spread"),
            album("Elsewhere/B", "e", "Spread"),
            # Compilations: MusicBrainz's Various Artists is no artist to look up.
            album("Various Artists/2016 - Mix", artists.VARIOUS_ARTISTS, "Various Artists"),
        ]
    )
    assert {k: v["folder"] for k, v in found.items()} == {
        "a": "Band",
        "b": None,
        "c": None,
        "d": None,
        # In two folders: the one that has its name.
        "e": "Spread",
    }
    assert found["a"]["name"] == "Band" and found["a"]["albums"] == [
        "Band/2001 - One",
        "Band/2003 - Two",
    ]


def folders(*albums: dict[str, Any]) -> dict[str, str | None]:
    return {k: v["folder"] for k, v in artists.album_artists(list(albums)).items()}


def test_a_folder_with_the_artist_s_name_is_its_own_whatever_else_is_in_it() -> None:
    """One album not identified yet, or by someone else, in an artist's folder left the artist
    out of every look-up (rc.29 findings)."""
    unknown = credited("Band/Demos", [{"tags": {"albumartist": "Band"}}])
    assert folders(album("Band/2001 - One", "a", "Band"), unknown) == {"a": "Band"}
    assert folders(
        album("Band/2001 - One", "a", "Band"), album("Band/2005 - Guest", "b", "Guest")
    ) == {"a": "Band", "b": None}
    # As folders spell names: without what they can't hold, and "The" last or not at all.
    assert folders(album("AC_DC/A", "a", "AC/DC"), album("AC_DC/B", "", "")) == {"a": "AC_DC"}
    for folder in ("Beatles, The", "Beatles", "the beatles"):
        assert folders(album(f"{folder}/A", "a", "The Beatles"), album(f"{folder}/B", "", "")) == {
            "a": folder
        }
    # Two spellings, two folders: the one with more of its albums.
    assert folders(
        album("Jay-Z/A", "a", "Jay-Z"),
        album("JAY Z/B", "a", "JAY Z"),
        album("JAY Z/C", "a", "JAY Z"),
    ) == {"a": "JAY Z"}
    # Two artists of one name: the one with more albums there, or neither.
    one, two, three = (
        album("Nirvana/A", "a", "Nirvana"),
        album("Nirvana/B", "a", "Nirvana"),
        album("Nirvana/C", "b", "Nirvana"),
    )
    assert folders(one, two, three) == {"a": "Nirvana", "b": None}
    assert folders(one, three) == {"a": None, "b": None}
    # A folder that is an album's as well: a picture there would be its cover.
    assert folders(
        album("Band", "a", "Band"), album("Band/X", "", ""), album("Band/Y", "a", "Band")
    ) == {"a": None}
    # A name of signs alone is compared as it is.
    assert folders(album("!!!/A", "a", "!!!"), album("!!!/B", "", "")) == {"a": "!!!"}


def test_disc_folders_are_no_artist_s() -> None:
    """An album of disc folders counted as albums of an artist named after the album, whose
    folder the artist's own then wasn't the only one (rc.29 findings)."""
    rows = [
        album("Band/2001 - One", "a", "Band"),
        album("Band/2003 - Two/CD1", "a", "Band"),
        album("Band/2003 - Two/CD2", "a", "Band"),
    ]
    rows = artists.joined(rows, {"Band/2003 - Two": ["Band/2003 - Two/CD1", "Band/2003 - Two/CD2"]})
    [(_, band)] = artists.album_artists(rows).items()
    assert band["folder"] == "Band"
    assert band["albums"] == ["Band/2001 - One", "Band/2003 - Two"]


def test_an_album_with_several_artists_is_listed_under_each() -> None:
    """Decision 0080: filed under the first credited artist (0062), so only its folder counts
    for the first; the others keep their own folder, and are listed with it."""
    duets = credited(
        "Roof/2019 - Duets",
        [
            {
                "tags": {
                    "mb_albumartistid": "a",
                    "albumartist": "Roof & Kite",
                    "albumartists": ["Roof", "Kite"],
                    "mbartists": ["a", "k"],
                    "mb_albumid": "r",
                }
            }
        ],
    )
    found = artists.album_artists(
        [album("Roof/2017 - Alone", "a", "Roof"), duets, album("Kite/2021 - Paper", "k", "Kite")]
    )
    assert found["a"]["folder"] == "Roof" and found["k"]["folder"] == "Kite"
    assert found["a"]["name"] == "Roof" and found["k"]["name"] == "Kite"
    assert found["k"]["albums"] == ["Roof/2019 - Duets", "Kite/2021 - Paper"]
    assert found["k"]["shared"] == ["Roof/2019 - Duets"] == found["a"]["shared"]
    assert artists.several([duets]) == {
        "Roof/2019 - Duets": {"release": "r", "credits": [("a", "Roof"), ("k", "Kite")]}
    }
    assert artists.shown_of([("a", "Roof"), ("k", "Kite")], None) == "a"
    assert artists.shown_of([("a", "Roof"), ("k", "Kite")], "k") == "k"
    assert artists.shown_of([("a", "Roof"), ("k", "Kite")], "gone") == "a"


def test_a_refresh_asks_only_for_what_it_is_of(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Decision 0131: the biography alone, held against the one there is."""
    services = Services(
        {
            f"https://musicbrainz.org/ws/2/artist/{MBID}": musicbrainz(),
            "https://www.wikidata.org/": WIKIDATA,
            "https://en.wikipedia.org/": WIKIPEDIA,
        }
    )
    monkeypatch.setattr(matching, "_session", lambda: services)
    monkeypatch.setattr(matching, "install_hook", lambda *_: None)
    there: dict[str, Any] = {
        **{"root": str(tmp_path), "folder": "", "tracks": False, "topics": ["bio"]},
        **{"written": [], "files": [], "albums": [], "seen": "x", "chosen": []},
    }
    params: dict[str, Any] = {
        "user_agent": "test",
        "staging": str(tmp_path / "staging"),
        "order": {"picture": [], "background": [], "biography": ["wikipedia"]},
        "keys": {"fanart": "K"},
        "refresh": {"group": "g", "mine": False, "topics": ["bio"]},
    }

    def came(text: str, *chosen: str) -> dict[str, Any]:
        has = {"bio": {"text": text, "source": "Wikipedia"}}
        asked = {**params, "there": {**there, "has": has, "chosen": [*chosen]}}
        return artists.look_up(MBID, asked, None)  # type: ignore[arg-type]

    new = came("They were three.")
    assert new["takes"] == ["bio"] and new["bio"]["text"] == "The Band were a made-up group."
    [change] = new["fresh"]["changes"]
    assert (change["topic"], change["source"]) == ("bio", "Wikipedia")
    same = came("The Band were a made-up group.")
    assert (same["takes"], same["fresh"]["same"], "bio" in same) == ([], {"bio": 1}, False)
    kept = came("They were three.", "bio")
    assert kept["takes"] == [] and [k["topic"] for k in kept["fresh"]["kept"]] == ["bio"]
    assert not any("fanart" in url or "commons" in url for url, _, _ in services.asked)
