# SPDX-License-Identifier: GPL-3.0-or-later
"""The curator's side of matching, with beets' objects but no outside service."""

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from gexis_curator import covering, limits, matching
from gexis_curator.outside import USER_AGENT


class Slots:
    """Records the turns asked for and the answers reported, as the service would see them."""

    def __init__(self) -> None:
        self.asked: list[str] = []
        self.answered: list[tuple[str, int, float | None]] = []

    def slot(self, host: str, *, urgent: bool = False) -> None:
        self.asked.append(host)

    def answered_(
        self, host: str, status: int, wait: float | None = None, took: float | None = None
    ) -> None:
        # How long it took is the log's (decision 0061); what is kept here is what limits.
        assert took is None or took >= 0
        self.answered.append((host, status, wait))


@pytest.fixture
def server() -> Iterator[tuple[str, list[dict[str, Any]], dict[str, Any]]]:
    seen: list[dict[str, Any]] = []
    reply: dict[str, Any] = {"status": 200, "body": "{}", "headers": {}}

    class Handler(BaseHTTPRequestHandler):
        def _answer(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            seen.append(
                {
                    "path": self.path,
                    "headers": dict(self.headers),
                    "body": self.rfile.read(length).decode(),
                }
            )
            if reply.get("before"):  # what it answers first, one after another
                self.send_response(reply["before"].pop(0))
                self.end_headers()
                return
            self.send_response(reply["status"])
            for key, value in reply["headers"].items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(reply["body"].encode())

        do_GET = do_POST = _answer

        def log_message(self, *args: Any) -> None:
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}", seen, reply
    httpd.shutdown()


@pytest.fixture
def hooked() -> Iterator[Slots]:
    import urllib3.connectionpool

    pool = urllib3.connectionpool.HTTPConnectionPool
    pool._curator_hooked = False  # type: ignore[attr-defined]
    original, whole = pool._make_request, pool.urlopen
    slots = Slots()
    shim: Any = type("S", (), {"slot": slots.slot, "answered": slots.answered_})()
    matching.install_hook(shim, USER_AGENT)
    yield slots
    pool._make_request = original  # type: ignore[method-assign]
    pool.urlopen = whole  # type: ignore[method-assign]


def test_every_request_waits_its_turn_and_names_the_curator(
    hooked: Slots, server: tuple[str, list[dict[str, Any]], dict[str, Any]]
) -> None:
    import requests

    url, seen, reply = server
    reply.update(status=503, headers={"Retry-After": "7"})
    assert (
        requests.get(url + "/x", headers={"User-Agent": "beets/2.15.0"}, timeout=5).status_code
        == 503
    )
    assert seen[0]["headers"]["User-Agent"] == USER_AGENT
    assert hooked.asked == ["127.0.0.1"]
    assert hooked.answered == [("127.0.0.1", 503, 7.0)]


def test_a_cover_source_is_asked_in_its_turn_naming_the_curator(
    hooked: Slots, server: tuple[str, list[dict[str, Any]], dict[str, Any]]
) -> None:
    """Every request of a cover look-up waits its turn and names the curator, one asked again
    included; a busy service is asked twice, no more."""
    url, seen, reply = server
    reply.update(status=503)
    with pytest.raises(covering.Unasked) as error:
        covering.ask("caa", url + "/release/r1")
    assert error.value.away.text() == "Cover Art Archive was busy. Ask again later."
    assert [r["headers"]["User-Agent"] for r in seen] == [USER_AGENT, USER_AGENT]
    assert hooked.asked == ["127.0.0.1", "127.0.0.1"]
    # A source whose key is refused is asked once, and says where to look.
    seen.clear()
    reply.update(status=401)
    with pytest.raises(covering.Unasked) as refused:
        covering.ask("fanart", url + "/albums/g", {"api-key": "K"})
    assert len(seen) == 1 and "Check it in Settings" in refused.value.away.text()
    reply.update(status=404)
    assert covering.ask("caa", url + "/release/r2") is None


def test_a_service_asked_too_often_is_asked_again(
    hooked: Slots, server: tuple[str, list[dict[str, Any]], dict[str, Any]]
) -> None:
    """Discogs refused five folders of 57, and each was lost (George's log of 29 December)."""
    import requests

    url, seen, reply = server
    reply["before"] = [429, 429]
    assert requests.get(url + "/x", timeout=5).status_code == 200
    assert len(seen) == 3 and [status for _, status, _ in hooked.answered] == [429, 429, 200]
    # Not for ever, and what was sent there isn't sent twice.
    reply["status"] = 429
    assert requests.get(url + "/x", timeout=5).status_code == 429
    assert len(seen) == 7
    assert requests.post(url + "/x", data={"a": 1}, timeout=5).status_code == 429
    assert len(seen) == 8


def test_identify_sends_keys_in_headers_and_keeps_the_best_result(
    hooked: Slots,
    server: tuple[str, list[dict[str, Any]], dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url, seen, reply = server
    monkeypatch.setattr(matching, "fingerprint", lambda path: (180, "AQAAfingerprint"))
    reply["body"] = json.dumps(
        {
            "status": "ok",
            "results": [
                {"score": 0.4, "recordings": [{"id": "weak"}]},
                {"score": 0.93, "recordings": [{"id": "rec-1"}, {"id": "rec-2"}]},
            ],
        }
    )
    known = matching.identify(Path("a.mp3"), "APPKEY9", "USERKEY9", url + "/v2/lookup")
    assert isinstance(known, matching.Known)
    assert (known, known.score) == (["rec-1", "rec-2"], 0.93)
    request = seen[0]
    assert (request["headers"]["Acoustid-App-Key"], request["headers"]["Acoustid-User-Key"]) == (
        "APPKEY9",
        "USERKEY9",
    )
    assert "KEY9" not in request["path"] + request["body"]
    assert "fingerprint=AQAAfingerprint" in request["body"]
    reply["body"] = json.dumps(
        {"status": "ok", "results": [{"score": 0.3, "recordings": [{"id": "x"}]}]}
    )
    assert matching.identify(Path("a.mp3"), "A", "U", url + "/v2/lookup") == []
    # Refused as busy: asked a few times, and then said plainly.
    seen.clear()
    reply.update(status=429, body=json.dumps({"status": "error", "error": {"code": 14}}))
    with pytest.raises(matching.Failed, match="AcoustID didn’t answer"):
        matching.identify(Path("a.mp3"), "A", "U", url + "/v2/lookup")
    assert len(seen) == 4
    # A key it doesn't know is no matter of trying again.
    seen.clear()
    reply.update(status=400, body=json.dumps({"status": "error", "error": {"code": 6}}))
    with pytest.raises(matching.Failed, match=r"refused to answer \(HTTP 400, error 6\)"):
        matching.identify(Path("a.mp3"), "A", "U", url + "/v2/lookup")
    assert len(seen) == 1
    # No fingerprint made of the file: None, not "nothing known" (rc.13 findings).
    monkeypatch.setattr(matching, "fingerprint", lambda _path: None)
    assert matching.identify(Path("a.mp3"), "A", "U", url + "/v2/lookup") is None


def test_one_refusal_of_acoustid_is_asked_again(
    server: tuple[str, list[dict[str, Any]], dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    url, seen, reply = server
    monkeypatch.setattr(matching, "fingerprint", lambda path: (180, "AQAAfingerprint"))
    said = {"status": "ok", "results": [{"score": 0.93, "recordings": [{"id": "rec-1"}]}]}
    reply.update(before=[503, 200], body=json.dumps(said))  # busy, then not even JSON
    assert matching.identify(Path("a.mp3"), "A", "U", url + "/v2/lookup") == ["rec-1"]
    assert len(seen) == 3
    with pytest.raises(matching.Failed, match="AcoustID didn’t answer"):
        matching.identify(Path("a.mp3"), "A", "U", "http://127.0.0.1:9/v2/lookup")


def test_what_acoustid_said_is_handed_over_when_it_stays_away(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    class Item:
        def __init__(self, name: str) -> None:
            self.path = str(tmp_path / name).encode()

    def identify(path: Path, _app: str, _user: str) -> list[str] | None:
        if path.name == "3.flac":
            raise matching.Failed("AcoustID didn’t answer.")
        known = matching.Known({"1.flac": ["rec-1"], "2.flac": []}[path.name])
        known.score = 0.71
        return known if known else []

    monkeypatch.setattr(matching, "identify", identify)
    told: list[Any] = []
    slots: Any = type("S", (), {"call": lambda _self, *said: told.append(said)})()
    params = {"library": 4, "acoustid": {"app": "A", "user": "U"}}
    with pytest.raises(matching.Failed, match="AcoustID didn’t answer"):
        matching._listened("In", [Item(f"{n}.flac") for n in (1, 2, 3)], params, slots)
    kept = {"heard": {"1.flac": ["rec-1"], "2.flac": []}, "scores": {"1.flac": 0.71}}
    assert told == [("match.heard", {"library": 4, "folder": "In", **kept})]
    # The next try has it from there, how well each was known too.
    items = [Item(f"{n}.flac") for n in (1, 2)]
    again = matching._recordings(items, {**params, **kept})
    assert (dict(again), again.scores) == (kept["heard"], kept["scores"])


def candidate(distance: float, files: int, agree: int) -> dict[str, Any]:
    return {"distance": distance, "acoustid": {"files": files, "agree": agree}}


def test_sure_needs_the_threshold_and_acoustid_on_every_file_it_knows() -> None:
    assert matching.sure(candidate(0.0013, 10, 10), 0.04)
    assert matching.sure(candidate(0.04, 0, 0), 0.04)  # no recordings: distance decides
    assert not matching.sure(candidate(0.041, 10, 10), 0.04)
    assert not matching.sure(candidate(0.01, 10, 9), 0.04)


def test_the_naming_template() -> None:
    template = "%albumartist%/%year% - %album%/%track% %title%"
    fields = {
        "albumartist": "AC/DC",
        "year": 2009,
        "album": "Galaxy: Sleep?",
        "track": 3,
        "title": "Star",
    }
    assert matching.path_for(template, fields, ".mp3") == "AC_DC/2009 - Galaxy_ Sleep_/03 Star.mp3"
    assert matching.path_for(template, {"title": "x"}, ".flac") == "Unknown/Unknown/x.flac"
    assert (
        matching.path_for(template, {"albumartist": "Blink-182", "album": "A"}, ".mp3")
        == "Blink-182/A/Unknown.mp3"
    )
    assert matching.path_for("%albumartist%/%title%", {}, ".ogg") == "Unknown/Unknown.ogg"


def test_an_album_of_several_artists_is_filed_under_the_first() -> None:
    """George, decision 0062: "X presents Y" goes in X's folder; its file name and tags
    keep the whole credit. One artist, or a list of one, is named as before."""
    template = "%albumartist%/%year% - %album%/%albumartist% - %track% %title%"
    fields = {
        "albumartist": "Pier presents Lantern",
        "albumartists": ["Pier", "Lantern"],
        "year": 2008,
        "album": "Harbour",
        "track": 1,
        "title": "Tide",
    }
    assert (
        matching.path_for(template, fields, ".flac")
        == "Pier/2008 - Harbour/Pier presents Lantern - 01 Tide.flac"
    )
    alone = {**fields, "albumartist": "Pier", "albumartists": ["Pier"]}
    assert matching.path_for(template, alone, ".flac") == "Pier/2008 - Harbour/Pier - 01 Tide.flac"
    # A match keeps the credited artists with what the names are made from.
    assert matching._names_of(fields)["albumartists"] == ["Pier", "Lantern"]
    assert "albumartists" not in matching._names_of(alone)
    # Several values read from a file's own tags: the first names the folder, all the file.
    read = {**fields, "albumartist": ["Pier", "Lantern"]}
    read.pop("albumartists")
    assert (
        matching.path_for(template, read, ".flac")
        == "Pier/2008 - Harbour/Pier, Lantern - 01 Tide.flac"
    )


def _match(tmp_path: Path) -> Any:
    import os

    os.environ["BEETSDIR"] = str(tmp_path / "beets")
    from beets.autotag.distance import Distance
    from beets.autotag.hooks import AlbumInfo, TrackInfo
    from beets.autotag.match import AlbumMatch
    from beets.library import Item

    tracks = [
        TrackInfo(title="Star", track_id="rec-1", index=1, length=200.0, artist="AAGSF"),
        TrackInfo(title="Moon", track_id="rec-2", index=2, length=210.0, artist="AAGSF"),
    ]
    info = AlbumInfo(
        tracks=tracks,
        album="Galaxy Sleep",
        album_id="rel-1",
        artist="AAGSF",
        year=2009,
        releasegroup_id="rg-1",
        country="DE",
        label="Netlabel",
    )
    items = [
        Item(
            path=str(tmp_path / "01 tmp.mp3").encode(),
            title="tmp",
            track=1,
            album="Galaxy Sleep",
            artist="AAGSF",
        ),
        Item(
            path=str(tmp_path / "02 Moon.mp3").encode(),
            title="Moon",
            track=2,
            album="Galaxy Sleep",
            artist="AAGSF",
        ),
    ]
    distance = Distance()
    distance.add("tracks", 0.1)
    return AlbumMatch(distance, info, dict(zip(items, tracks, strict=True)), [], [])


def test_describe_shows_why_and_whether_acoustid_agrees(tmp_path: Path) -> None:
    shown = matching.describe(_match(tmp_path), {"01 tmp.mp3": ["rec-1"], "02 Moon.mp3": ["rec-9"]})
    assert (shown["release"], shown["title"], shown["year"], shown["tracks"]) == (
        "rel-1",
        "Galaxy Sleep",
        2009,
        2,
    )
    assert shown["acoustid"] == {"files": 2, "agree": 1}
    assert [(f["file"], f["track"], f["agrees"]) for f in shown["files"]] == [
        ("01 tmp.mp3", 1, True),
        ("02 Moon.mp3", 2, False),
    ]
    assert shown["penalties"] and shown["distance"] > 0
    assert [f["fingerprint"] for f in shown["files"]] == ["matches", "differs"]


def test_describe_names_the_tracks_no_file_fits(tmp_path: Path) -> None:
    """The folders view lists a release's tracks without a file by name (decision 0073)."""
    from beets.autotag.hooks import TrackInfo

    whole = _match(tmp_path)
    third = TrackInfo(
        title="Comet", track_id="rec-3", index=3, medium=1, medium_index=3, length=95.0
    )
    whole.info.tracks.append(third)
    whole.extra_tracks.append(third)
    shown = matching.describe(whole, {})
    assert shown["missing_tracks"] == 1
    assert shown["missing"] == [
        {"track": 3, "disc": 1, "title": "Comet", "length": 95.0, "recording": "rec-3"}
    ]

    # What AcoustID said of each file, not "not checked" for all but those it knew (rc.13).
    def states(recordings: dict[str, list[str] | None]) -> list[str]:
        return [f["fingerprint"] for f in matching.describe(_match(tmp_path), recordings)["files"]]

    assert states({"01 tmp.mp3": [], "02 Moon.mp3": None}) == ["unknown", "unread"]
    assert states({}) == ["off", "off"]  # no AcoustID key: nothing asked
    unknown = matching.describe(_match(tmp_path), {"01 tmp.mp3": [], "02 Moon.mp3": None})
    assert unknown["acoustid"] == {"files": 0, "agree": 0}


def test_changes_are_worked_out_in_memory(tmp_path: Path) -> None:
    found = matching.changes(
        _match(tmp_path), "%albumartist%/%year% - %album%/%track% %title%", "In"
    )
    first = found[0]
    assert first["file"] == "01 tmp.mp3"
    assert {"field": "title", "from": "tmp", "to": "Star"} in first["tags"]
    assert {"field": "mb_albumid", "from": None, "to": "rel-1"} in first["tags"]
    assert first["path"] == {"from": "In/01 tmp.mp3", "to": "AAGSF/2009 - Galaxy Sleep/01 Star.mp3"}
    assert not (tmp_path / "01 tmp.mp3").exists()  # nothing was written anywhere
    # What the name is made from, so a new template renames it later (ph-first-release).
    names = first["names"]
    assert (names["albumartist"], names["album"], names["year"], names["track"]) == (
        "AAGSF",
        "Galaxy Sleep",
        2009,
        1,
    )
    assert matching.path_for("%album%/%title%", names, ".mp3") == "Galaxy Sleep/Star.mp3"


def test_each_disc_is_numbered_from_one_and_named_with_its_disc(tmp_path: Path) -> None:
    """rc.9 findings: as MusicBrainz and Picard number them, and names that don't clash."""
    import os

    os.environ["BEETSDIR"] = str(tmp_path / "beets")
    from beets.autotag.distance import Distance
    from beets.autotag.hooks import AlbumInfo, TrackInfo
    from beets.autotag.match import AlbumMatch
    from beets.library import Item

    tracks = [
        TrackInfo(
            title=t,
            track_id=f"rec-{i}",
            index=i,
            medium=disc,
            medium_index=n,
            medium_total=2,
            length=200.0,
            artist="AAGSF",
        )
        for i, (t, disc, n) in enumerate(
            [("Star", 1, 1), ("Moon", 1, 2), ("Sun", 2, 1), ("Dust", 2, 2)], start=1
        )
    ]
    info = AlbumInfo(
        tracks=tracks, album="Galaxy Sleep", album_id="rel-1", artist="AAGSF", year=2009, mediums=2
    )
    items = [
        Item(
            path=str(tmp_path / f"{i:02d}.mp3").encode(),
            title=t.title,
            track=i,
            album="Galaxy Sleep",
            artist="AAGSF",
        )
        for i, t in enumerate(tracks, start=1)
    ]
    match = AlbumMatch(Distance(), info, dict(zip(items, tracks, strict=True)), [], [])
    found = matching.changes(match, "%albumartist%/%album%/%track% %title%", "In")
    after = [
        (
            {**f["names"]}.get("disc"),
            f["names"]["track"],
            f["names"].get("tracktotal"),
            f["path"]["to"],
        )
        for f in found
    ]
    assert after == [
        (1, 1, 2, "AAGSF/Galaxy Sleep/1-01 Star.mp3"),
        (1, 2, 2, "AAGSF/Galaxy Sleep/1-02 Moon.mp3"),
        (2, 1, 2, "AAGSF/Galaxy Sleep/2-01 Sun.mp3"),
        (2, 2, 2, "AAGSF/Galaxy Sleep/2-02 Dust.mp3"),
    ]
    # A pattern with the disc in it is left as it is.
    assert matching.path_for("%disc%/%track% %title%", found[2]["names"], ".mp3") == "02/01 Sun.mp3"


def _two_artists(tmp_path: Path) -> Any:
    """A match whose first track is credited to two artists, on real files."""
    import os
    import shutil

    from mediafile import MediaFile

    os.environ["BEETSDIR"] = str(tmp_path / "beets")
    from beets.autotag.distance import Distance
    from beets.autotag.hooks import AlbumInfo, TrackInfo
    from beets.autotag.match import AlbumMatch
    from beets.library import Item

    silence = Path(__file__).parents[1] / "fixtures" / "free" / "silence"
    names = ("01.flac", "02.m4a", "03.mp3")
    for name, source in zip(names, ("silence.flac", "silence.m4a", "silence.mp3"), strict=True):
        shutil.copyfile(silence / source, tmp_path / name)
        media = MediaFile(str(tmp_path / name))
        media.artist, media.albumartist = "Tryad", "Tryad"
        media.save()
    tracks = [
        TrackInfo(
            title=f"T{i}",
            track_id=f"rec-{i}",
            index=i,
            length=1.0,
            artist="Tryad feat. Joana Smith",
            artists=["Tryad", "Joana Smith"],
        )
        for i in (1, 2, 3)
    ]
    info = AlbumInfo(
        tracks=tracks, album="Piano", album_id="rel-2", artist="Tryad", artists=["Tryad"]
    )
    items = [Item.from_path(str(tmp_path / name)) for name in names]
    return AlbumMatch(Distance(), info, dict(zip(items, tracks, strict=True)), [], [])


@pytest.mark.parametrize(
    ("forms", "flac", "m4a"),
    [
        # Lyrion alone: several values where it shows them apart, '; ' in M4A.
        (
            {"artist": {"vorbis": "values", "mp4": "semicolon", "id3v24": "values"}},
            ["Tryad", "Joana Smith"],
            "Tryad; Joana Smith",
        ),
        # No profile, or Plex: the credit as printed.
        ({}, "Tryad feat. Joana Smith", "Tryad feat. Joana Smith"),
    ],
)
def test_several_artists_take_the_library_s_form(
    tmp_path: Path, forms: dict[str, dict[str, str]], flac: Any, m4a: Any
) -> None:
    found = {c["file"]: c for c in matching.changes(_two_artists(tmp_path), "%title%", "", forms)}
    artist = {
        name: next(t for t in c["tags"] if t["field"] == "artist") for name, c in found.items()
    }
    assert artist["01.flac"] == {"field": "artist", "from": "Tryad", "to": flac}
    assert artist["02.m4a"]["to"] == m4a
    assert found["01.flac"]["credit"]["kind"] == "FLAC"
    assert found["02.m4a"]["credit"]["now"] == {"artist": ["Tryad"], "albumartist": ["Tryad"]}
    # The album artist is one name: unchanged, so no change is proposed.
    assert not any(t["field"] == "albumartist" for c in found.values() for t in c["tags"])


@pytest.mark.parametrize(
    ("template", "fault"),
    [
        ("%albumartist%/%year% - %album%/%track% %title%", None),
        ("%album%/%disc%-%track% %title%", None),
        ("%title%", None),
        ("", "empty"),
        ("/%album%/%title%", "empty"),
        ("%album%//%title%", "empty"),
        ("%genre%/%title%", "unknown"),
        ("%artist%/%album%/%title%", "split"),
        ("%album%/%disc%/%track%", "split"),
        ("%albumartist%/%album%", "clash"),
    ],
)
def test_what_a_naming_template_may_use(template: str, fault: str | None) -> None:
    """ph-first-release: folders take album fields only; the file name needs %track% or %title%."""
    assert matching.template_fault(template) == fault


def test_a_pick_asks_acoustid_only_of_files_its_match_didnt_hear(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """George's diagnostics, 18 December 2026: a pick asked AcoustID again of every file
    its match had just asked about. Given what the match heard, it asks only of the rest."""
    asked: list[str] = []

    def identify(path: Path, app_key: str, user_key: str) -> list[str] | None:
        asked.append(path.name)
        return ["rec-" + path.stem]

    class Item:
        def __init__(self, name: str) -> None:
            self.path = str(tmp_path / name).encode()

    monkeypatch.setattr(matching, "identify", identify)
    items = [Item("01 a.flac"), Item("02 b.flac"), Item("03 c.flac")]
    keys = {"acoustid": {"app": "APP", "user": "USER"}}
    heard = {"01 a.flac": ["rec-heard"], "02 b.flac": None}
    found = matching._recordings(items, {**keys, "heard": heard})
    assert found == {"01 a.flac": ["rec-heard"], "02 b.flac": None, "03 c.flac": ["rec-03 c"]}
    assert asked == ["03 c.flac"]
    # Without what was heard, or without AcoustID, as before.
    assert matching._recordings(items, keys)["01 a.flac"] == ["rec-01 a"]
    assert matching._recordings(items, {"heard": heard}) == {}


def _rich(tmp_path: Path, **album: Any) -> Any:
    """A match with more of what MusicBrainz gives (decision 0067), and files that have
    some of it already."""
    import os

    os.environ["BEETSDIR"] = str(tmp_path / "beets")
    from beets.autotag.distance import Distance
    from beets.autotag.hooks import AlbumInfo, TrackInfo
    from beets.autotag.match import AlbumMatch
    from beets.library import Item

    tracks = [
        TrackInfo(
            title="Spring",
            track_id="rec-1",
            index=1,
            length=200.0,
            artist="Made-up Ensemble",
            composers=["A Composer"],
            composer_sort="Composer, A",
            mb_workid="work-1",
            isrc=None,
            disctitle="First disc",
        ),
    ]
    info = AlbumInfo(
        tracks=tracks,
        album="Seasons",
        album_id="rel-1",
        artist="Made-up Ensemble",
        releasegroup_id="rg-1",
        **{
            "year": 2011,
            "month": 11,
            "day": 3,
            "original_year": 2000,
            "original_month": 2,
            "original_day": 6,
            "albumstatus": "Official",
            "media": "Digital Media",
            "script": "Latn",
            "language": "eng",
            "catalognum": None,
            **album,
        },
    )
    item = Item(
        path=str(tmp_path / "01 Spring.mp3").encode(),
        title="Spring",
        track=1,
        album="Seasons",
        artist="Made-up Ensemble",
        year=2010,
        month=5,
        day=2,
        isrc="XX0000000009",
        catalognum="CAT-9",
    )
    distance = Distance()
    distance.add("tracks", 0.1)
    return AlbumMatch(distance, info, {item: tracks[0]}, [], [])


def test_more_from_musicbrainz_is_filled_but_never_removed(tmp_path: Path) -> None:
    """Decision 0067: what MusicBrainz has is written; what it hasn't, the file keeps."""
    [change] = matching.changes(_rich(tmp_path), "%album%/%title%", "")
    tags = {t["field"]: (t["from"], t["to"]) for t in change["tags"]}
    assert tags["composers"] == (None, ["A Composer"])
    assert tags["composer_sort"] == (None, "Composer, A")
    assert tags["mb_workid"] == (None, "work-1")
    assert tags["disctitle"] == (None, "First disc")
    assert tags["albumstatus"] == (None, "Official")
    assert tags["media"] == (None, "Digital Media")
    assert (tags["year"], tags["month"], tags["day"]) == ((2010, 2011), (5, 11), (2, 3))
    assert tags["original_month"] == (None, 2)
    # MusicBrainz has no ISRC or catalogue number for it: the file's stay.
    assert "isrc" not in tags and "catalognum" not in tags
    assert change["dates"] == {
        "date": ["2010-05-02", "2011-11-03"],
        "original": [None, "2000-02-06"],
    }


def test_a_new_year_without_a_month_takes_the_month_away(tmp_path: Path) -> None:
    [change] = matching.changes(_rich(tmp_path, month=None, day=None), "%album%/%title%", "")
    tags = {t["field"]: (t["from"], t["to"]) for t in change["tags"]}
    assert (tags["year"], tags["month"], tags["day"]) == ((2010, 2011), (5, None), (2, None))
    assert change["dates"]["date"] == ["2010-05-02", "2011"]


def test_an_id3v23_file_isnt_offered_what_it_cant_hold(tmp_path: Path) -> None:
    [change] = matching.changes(_rich(tmp_path), "%album%/%title%", "", v23=True)
    fields = {t["field"] for t in change["tags"]}
    assert "original_year" in fields and "composers" in fields
    assert not fields & {"original_month", "original_day"}
    # Its disc subtitle goes in TSST, which Lyrion reads there (Finding 015).
    assert "disctitle" in fields
    assert change["dates"]["original"] == [None, "2000"]


def _release(rid: str, title: str, year: int, country: str, media: str, prefix: str) -> Any:
    from beets.autotag.hooks import AlbumInfo, TrackInfo

    lengths = [200.0 + 7 * i for i in range(17)]
    if prefix == "a":  # other versions, other lengths
        lengths = [n + 35 for n in lengths]
    tracks = [
        TrackInfo(
            title=f"Song {i + 1}",
            track_id=f"{prefix}{i:07d}-0000-4000-8000-000000000000",
            length=lengths[i],
            index=i + 1,
            medium=1,
            medium_index=i + 1,
        )
        for i in range(17)
    ]
    return AlbumInfo(
        tracks=tracks,
        album=title,
        album_id=rid,
        artist="Made-up Artist",
        artist_id="ar",
        year=year,
        country=country,
        media=media,
        original_year=2004,
        data_source="MusicBrainz",
    )


def test_fingerprints_weigh_in_place_of_the_files_old_recording_ids() -> None:
    # George, rc.15 (0069): 9 files tagged with release A's IDs, whose sound AcoustID hears
    # as release B's recordings. Weighed by their tags, A came first.
    import sys

    from beets import config
    from beets.library import Item
    from beets.util import get_most_common_tags

    config.read(user=False, defaults=True)
    matching._weigh_fingerprints()
    matching._weigh_fingerprints()  # once only, however often it is set up
    weighed = sys.modules["beets.autotag.distance"]
    a = _release("rel-a", "Album (original album)", 2017, "XW", "Digital Media", "a")
    b = _release("rel-b", "Album", 2004, "XE", "CD", "b")
    items = [
        Item(
            path=f"/made-up/{i + 1:02d}.flac".encode(),
            title=f"Song {i + 1}",
            artist="Made-up Artist",
            album="Album",
            albumartist="Made-up Artist",
            track=i + 1,
            disc=1,
            length=200.0 + 7 * i,
            year=2017,
            country="XW",
            mb_albumid="rel-a",
            mb_trackid=a.tracks[i].track_id,
            data_source="MusicBrainz",
        )
        for i in range(9)
    ]
    heard = {f"{i + 1:02d}.flac": [b.tracks[i].track_id] for i in range(9)}

    def scored(info: Any) -> float:
        pairs = [(item, info.tracks[item.track - 1]) for item in items]
        return float(weighed.distance(get_most_common_tags(items), info, pairs, 0))

    assert scored(a) < scored(b)  # no fingerprints heard: as beets weighs them
    with matching._hearing(heard):
        assert scored(b) < scored(a)
    assert items[0].mb_trackid == a.tracks[0].track_id  # the files' own IDs kept
    # A source other than MusicBrainz: its tracks aren't judged by fingerprints.
    other = _release("12345", "Album", 2004, "XE", "CD", "b")
    for track in other.tracks:
        track.track_id = "67890"
    with matching._hearing(heard):
        mixed = scored(other)
    assert mixed == scored(other)


def test_an_album_of_disc_folders_is_read_from_each(tmp_path: Path) -> None:
    """Decision 0076: an album's files from each disc folder, named from the album's
    folder; a file left as it is (skip) is left out by that name."""
    import os
    import shutil

    os.environ["BEETSDIR"] = str(tmp_path / "beets")
    silence = Path(__file__).parents[1] / "fixtures" / "free" / "silence"
    for disc in ("CD1", "CD2"):
        (tmp_path / "Low" / disc).mkdir(parents=True)
        shutil.copyfile(silence / "silence.mp3", tmp_path / "Low" / disc / "01.mp3")
    (tmp_path / "Low" / "CD2" / "notes.txt").write_text("not audio")
    items = matching._items(tmp_path, "Low", (), ["CD1", "CD2"])
    assert [matching._name(i) for i in items] == ["CD1/01.mp3", "CD2/01.mp3"]
    left = matching._items(tmp_path, "Low", ["CD2/01.mp3"], ["CD1", "CD2"])
    assert [matching._name(i) for i in left] == ["CD1/01.mp3"]
    # A plain album folder is named as before.
    plain = matching._items(tmp_path / "Low", "CD1")
    assert [matching._name(i) for i in plain] == ["01.mp3"]


def test_tracks_in_another_albums_folder_are_found_by_sound_or_by_tags() -> None:
    """Decision 0078: a file on no track of its folder's release, heard as a recording
    another album has no file for, or without AcoustID tagged as that album's track."""
    from gexis_curator.proposals import strays

    north = {
        "folder": "Harbour Lights/North Pier",
        "title": "North Pier",
        "artist": "Harbour Lights",
        "missing": [
            {"title": "Gull Song", "recording": "rec-4"},
            {"title": "Shoreline", "recording": "rec-9"},
        ],
    }
    quiet: dict[str, Any] = {
        "folder": "Paper Boats/Quiet Hours",
        "extra": ["04 gull song.flac", "09 shoreline.flac", "memo.m4a"],
        "heard": {"04 gull song.flac": ["rec-4"]},
        "tags": {
            "09 shoreline.flac": {
                "album": "North Pier",
                "albumartist": "Harbour Lights",
                "title": "Shoreline",
            },
            "memo.m4a": {"title": "Voice memo"},
        },
    }
    assert strays([north, quiet]) == {
        "Harbour Lights/North Pier": [
            "Paper Boats/Quiet Hours/04 gull song.flac",
            "Paper Boats/Quiet Hours/09 shoreline.flac",
        ]
    }
    # Heard as something else, a file isn't taken by its tags.
    other = {**quiet, "heard": {**quiet["heard"], "09 shoreline.flac": ["rec-x"]}}
    assert strays([north, other]) == {
        "Harbour Lights/North Pier": ["Paper Boats/Quiet Hours/04 gull song.flac"]
    }
    # Left where they are, as the user chose.
    assert strays([{**north, "leave": True}, quiet]) == {}
    # One another album has already, and one that fitted no track when it was tried.
    gull, shore = (f"Paper Boats/Quiet Hours/{n}" for n in quiet["extra"][:2])
    assert strays([north, quiet], held={gull}) == {"Harbour Lights/North Pier": [shore]}
    assert strays([{**north, "tried": [gull, shore]}, quiet]) == {}


def test_what_an_album_was_matched_again_with_is_told_apart() -> None:
    """Which files from other folders are on a track of its release, and which on none:
    those aren't listed as files of its own folder (rc.27 findings)."""
    from gexis_curator.proposals import came_in, gathered_of, paths_of

    first = {
        "release": "r1",
        "files": [{"file": "01.mp3", "track": 1}, {"file": "B/x/2.mp3", "track": 2}],
        "extra_files": ["memo.mp3", "B/x/9.mp3"],
    }
    came = came_in({"candidates": [first]}, ["B/x/2.mp3", "B/x/9.mp3"], "r1")
    assert came == {
        "release": "r1",
        "files": [{"folder": "B/x", "file": "2.mp3", "track": 2}],
        "left": ["B/x/9.mp3"],
    }
    assert first["extra_files"] == ["memo.mp3"]
    assert paths_of(came) == ["B/x/2.mp3"]
    assert paths_of({"files": [{"folder": "", "file": "2.mp3"}]}) == ["2.mp3"]
    # On another release than the one they were gathered for, they aren't its files.
    assert gathered_of({"detail": {"gathered": came}}, "r1") == came
    assert gathered_of({"detail": {"gathered": came}}, "r2") == gathered_of(None, "r1") == {}
    assert came_in({}, ["B/x/2.mp3"], "r1")["left"] == ["B/x/2.mp3"]


def test_a_damaged_file_is_left_out_and_a_disk_that_fails_is_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One damaged file held its whole folder back (rc.27 findings); a share that doesn't
    answer still fails the album, to be tried again. A file gathered and moved since is
    left out too."""
    import os
    import shutil

    os.environ["BEETSDIR"] = str(tmp_path / "beets")
    folder = tmp_path / "Low"
    folder.mkdir()
    silence = Path(__file__).parents[1] / "fixtures" / "free" / "silence"
    shutil.copyfile(silence / "silence.mp3", folder / "01.mp3")
    (folder / "02.mp3").write_bytes(b"no sound in it")
    assert [matching._name(i) for i in matching._items(tmp_path, "Low")] == ["01.mp3"]
    assert [matching._name(i) for i in matching._items(tmp_path, "Low", extra=["Gone/3.mp3"])] == [
        "01.mp3"
    ]

    def dead(*_: Any, **__: Any) -> None:
        raise OSError(5, "Input/output error")

    monkeypatch.setattr(Path, "open", dead)
    with pytest.raises(matching.Failed, match="didn’t come from the disk: Input/output error"):
        matching._items(tmp_path, "Low")


def test_a_folder_of_two_albums_is_split_only_when_both_are_sure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Decision 0077: the files the best release leaves over, matched on their own; both
    sure, each album goes to its own folder; the second not sure, nothing is split."""
    import os

    os.environ["BEETSDIR"] = str(tmp_path / "beets")
    from beets.autotag.distance import Distance
    from beets.autotag.hooks import AlbumInfo, TrackInfo
    from beets.autotag.match import AlbumMatch
    from beets.library import Item

    def release(rel: str, title: str, names: list[str]) -> AlbumInfo:
        tracks = [
            TrackInfo(title=n, track_id=f"{rel}-{i}", index=i + 1, length=1.0, artist="A")
            for i, n in enumerate(names)
        ]
        return AlbumInfo(tracks=tracks, album=title, album_id=rel, artist="A", year=2020)

    def files(names: list[str]) -> list[Item]:
        return [
            Item(path=str(tmp_path / f"{n}.mp3").encode(), title=n, track=i + 1, artist="A")
            for i, n in enumerate(names)
        ]

    wire, road = release("wire", "Wire", ["W1", "W2"]), release("road", "Road", ["R1", "R2"])
    mine, left = files(["W1", "W2"]), files(["R1", "R2"])
    first = AlbumMatch(Distance(), wire, dict(zip(mine, wire.tracks, strict=True)), left, [])
    far = Distance()
    far.add("tracks", 1.0)
    answers = {"road": Distance()}

    class Found:
        def __init__(self, candidates: list[Any]) -> None:
            self.candidates = candidates

    def tag_album(source: Any, search_ids: list[str] | None = None) -> Found:
        if search_ids:
            return Found([AlbumMatch(Distance(), wire, dict(zip(mine, wire.tracks, strict=True)))])
        return Found([AlbumMatch(answers["road"], road, dict(zip(left, road.tracks, strict=True)))])

    monkeypatch.setattr("beets.autotag.match.tag_album", tag_album)
    monkeypatch.setitem(matching._ready, "sources", [])
    params = {"template": "%albumartist%/%album%/%track% %title%"}
    two = matching._two_albums(first, {}, params, "New music", 0.04)
    assert two is not None and two["state"] == "sure"
    parts = two["chosen"]["parts"]
    assert [(p["release"], p["files"]) for p in parts] == [
        ("wire", ["W1.mp3", "W2.mp3"]),
        ("road", ["R1.mp3", "R2.mp3"]),
    ]
    assert {c["path"]["to"].rsplit("/", 1)[0] for c in two["chosen"]["changes"]} == {
        "A/Wire",
        "A/Road",
    }
    answers["road"] = far
    assert matching._two_albums(first, {}, params, "New music", 0.04) is None


def test_one_album_twice_in_a_folder_is_two_copies_of_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """beets gives each track one of its files, whichever: the parts are whole copies all the
    same, the better first, by what plays (review of release candidate 31)."""
    import os

    os.environ["BEETSDIR"] = str(tmp_path / "beets")
    from beets.autotag.distance import Distance
    from beets.autotag.hooks import AlbumInfo, TrackInfo
    from beets.autotag.match import AlbumMatch
    from beets.library import Item

    tracks = [TrackInfo(title=f"T{n}", track_id=f"t{n}", index=n, length=1.0) for n in (1, 2, 3)]
    tide = AlbumInfo(tracks=tracks, album="Tide", album_id="tide", artist="A", year=2020)
    on = {
        Item(path=str(tmp_path / f"{n}.{kind}").encode(), title=f"T{n}", track=n, format=named): t
        for kind, named in (("mp3", "MP3"), ("flac", "FLAC"))
        for n, t in enumerate(tracks, 1)
    }
    by_name = {matching._name(item): item for item in on}

    def match(names: list[str], left: list[str]) -> AlbumMatch:
        mapping = {by_name[n]: on[by_name[n]] for n in names}
        return AlbumMatch(Distance(), tide, mapping, [by_name[n] for n in left], [])

    class Found:
        def __init__(self, items: list[Item]) -> None:
            self.candidates = [match([matching._name(i) for i in items], [])]

    monkeypatch.setattr("beets.autotag.match.tag_album", lambda source, **_: Found(source.items))
    monkeypatch.setitem(matching._ready, "sources", [])
    first = match(["1.mp3", "2.flac", "3.flac"], ["1.flac", "2.mp3", "3.mp3"])
    flac, mp3 = ["1.flac", "2.flac", "3.flac"], ["1.mp3", "2.mp3", "3.mp3"]
    params = {"template": "%albumartist%/%album%/%track% %title%"}
    for silent, copies in (([], [flac, mp3]), (["3.flac"], [mp3, flac])):
        two = matching._two_albums(first, {}, {**params, "silent": silent}, "In", 0.04)
        assert two is not None and two["state"] == "sure"
        assert [sorted(p["files"]) for p in two["chosen"]["parts"]] == copies
        assert {p["release"] for p in two["chosen"]["parts"]} == {"tide"}


def test_a_match_without_new_names_changes_only_tags(tmp_path: Path) -> None:
    """Decision 0071: Tidy new music with Rename unticked proposes no paths."""
    made = matching._proposal(
        _match(tmp_path), {}, {"template": "%album%/%title%", "names": False}, "Old"
    )
    assert made["changes"] and all(c["path"] is None for c in made["changes"])


def test_an_answer_that_takes_long_is_waited_for_and_asked_for_three_times(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """beets gave a mirror ten seconds, and asked seven times: a big release took it 48."""
    from beetsplug._utils.requests import TimeoutAndRetrySession

    for name in ("request", "setup_adapter"):
        monkeypatch.setattr(TimeoutAndRetrySession, name, getattr(TimeoutAndRetrySession, name))
    monkeypatch.setattr(matching, "PATIENCE", (5.0, 0.2))
    matching._patient()

    class Session(TimeoutAndRetrySession):  # beets keeps one of each class
        pass

    asked: list[str] = []

    class Never(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            asked.append(self.path)
            done.wait(5)

        def log_message(self, *_: Any) -> None:
            pass

    done = threading.Event()
    server = ThreadingHTTPServer(("127.0.0.1", 0), Never)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with pytest.raises(OSError):
            Session().get(f"http://127.0.0.1:{server.server_port}/release")
    finally:
        done.set()
        server.shutdown()
        server.server_close()
    assert len(asked) == limits.SILENT
