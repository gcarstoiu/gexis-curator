# SPDX-License-Identifier: GPL-3.0-or-later
"""Metadata sources from plugin folders (Phase 10, decision 0031): loaded into beets
from their folders, asked only for albums MusicBrainz has no sure match for, their
candidates named by source."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any

import pytest

from gexis_curator import matching


class Source:
    def __init__(self, name: str) -> None:
        self.data_source = name


def album_match(tmp_path: Path, source: str, release: str, distance: float) -> Any:
    os.environ["BEETSDIR"] = str(tmp_path / "beets")
    from beets.autotag.distance import Distance
    from beets.autotag.hooks import AlbumInfo, TrackInfo
    from beets.autotag.match import AlbumMatch
    from beets.library import Item

    track = TrackInfo(title="Morning", track_id=f"{release}-t1", index=1, length=200.0)
    info = AlbumInfo(tracks=[track], album="Afternoon Tapes", album_id=release, artist="Harbour")
    info.data_source = source
    item = Item(path=str(tmp_path / "01 Morning.flac").encode(), title="Morning", track=1)
    found = Distance()
    found.add("album", distance)
    return AlbumMatch(found, info, {item: track}, [], [])


@pytest.fixture
def asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[list[list[str]], dict[str, list[Any]]]:
    """beets' tag_album stood in: what each call's sources would answer."""
    import beets.autotag.match

    calls: list[list[str]] = []
    answers: dict[str, list[Any]] = {"MusicBrainz": [], "Discogs": []}

    class Proposal:
        def __init__(self, candidates: list[Any]) -> None:
            self.candidates = candidates

    def tag_album(_source: Any, search_ids: Any = None) -> Proposal:
        ", ".join(search_ids or [])  # as beets does, for its log
        names = [s.data_source for s in matching._active["now"]]
        calls.append(names)
        return Proposal([m for name in names for m in answers[name]])

    monkeypatch.setattr(beets.autotag.match, "tag_album", tag_album)
    from beets.library import Item

    items = [Item(path=str(tmp_path / "01 Morning.flac").encode(), title="Morning", track=1)]
    monkeypatch.setattr(matching, "setup", lambda *_a, **_k: None)
    monkeypatch.setattr(matching, "_items", lambda *_a: items)
    # What MusicBrainz gives beyond the names is test_wider's.
    monkeypatch.setattr(matching, "_wider", lambda *_a: [])
    monkeypatch.setattr(matching, "_recordings", lambda *_a: matching.Heard())
    monkeypatch.setitem(matching._ready, "sources", [Source("MusicBrainz"), Source("Discogs")])
    monkeypatch.setitem(matching._active, "now", matching._ready["sources"])
    covers: list[str] = []

    def front_cover(release: str) -> None:
        covers.append(release)

    monkeypatch.setattr(matching, "front_cover", front_cover)
    monkeypatch.setattr(matching, "changes", lambda *_a, **_k: [])
    answers["covers"] = covers
    return calls, answers


PARAMS = {
    "root": "/",
    "threshold": 0.04,
    "user_agent": "test",
    "template": "%album%/%title%",
}


def test_a_sure_musicbrainz_match_asks_no_other_source(
    tmp_path: Path, asked: tuple[list[list[str]], dict[str, list[Any]]]
) -> None:
    calls, answers = asked
    answers["MusicBrainz"] = [album_match(tmp_path, "MusicBrainz", "mb-1", 0.01)]
    answers["Discogs"] = [album_match(tmp_path, "Discogs", "123", 0.0)]
    result = matching.match_album("Album", PARAMS, None)  # type: ignore[arg-type]
    assert calls == [["MusicBrainz"]]
    assert result["state"] == "sure" and result["chosen"]["release"] == "mb-1"
    assert [c["source"] for c in result["candidates"]] == ["MusicBrainz"]
    # Covers are Covers' to look for: identifying asks no one for any (decision 0098).
    assert answers["covers"] == [] and result["chosen"]["cover"] is None


def test_without_a_sure_match_the_other_sources_join_the_list(
    tmp_path: Path, asked: tuple[list[list[str]], dict[str, list[Any]]]
) -> None:
    calls, answers = asked
    answers["MusicBrainz"] = [album_match(tmp_path, "MusicBrainz", "mb-1", 0.3)]
    answers["Discogs"] = [album_match(tmp_path, "Discogs", "123", 0.02)]
    result = matching.match_album("Album", PARAMS, None)  # type: ignore[arg-type]
    assert calls == [["MusicBrainz"], ["Discogs"]]
    assert [(c["source"], c["release"]) for c in result["candidates"]] == [
        ("Discogs", "123"),
        ("MusicBrainz", "mb-1"),
    ]
    # No file's fingerprint is known: distance alone makes the Discogs release sure.
    assert result["state"] == "sure" and result["chosen"]["release"] == "123"
    assert answers["covers"] == []


def test_fingerprints_keep_a_discogs_release_from_being_sure(
    tmp_path: Path, asked: tuple[list[list[str]], dict[str, list[Any]]]
) -> None:
    _, answers = asked
    answers["Discogs"] = [album_match(tmp_path, "Discogs", "123", 0.02)]
    import beets.library

    item = next(iter(answers["Discogs"][0].mapping))
    assert isinstance(item, beets.library.Item)
    # AcoustID knows the file: it names a MusicBrainz recording, which no Discogs track is.
    matching_recordings = matching.Heard({"01 Morning.flac": ["mb-recording"]})
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(matching, "_recordings", lambda *_a: matching_recordings)
        result = matching.match_album("Album", PARAMS, None)  # type: ignore[arg-type]
    assert result["state"] == "review"
    assert result["candidates"][0]["acoustid"] == {"files": 1, "agree": 0}


def test_a_release_id_is_always_text(tmp_path: Path) -> None:
    found = album_match(tmp_path, "Discogs", "123", 0.1)
    found.info.album_id = 123  # as beets' Discogs source keeps it
    assert matching.describe(found, {})["release"] == "123"


def test_a_folder_of_a_discogs_release_and_another_album_is_split(
    tmp_path: Path, asked: tuple[list[list[str]], dict[str, list[Any]]]
) -> None:
    """Its number was given to beets, which wants text: such a folder failed each time it was
    identified, with "expected str instance, int found" (George's log of 29 December 2026)."""
    from beets.library import Item

    calls, answers = asked
    first = album_match(tmp_path, "Discogs", "123", 0.0)
    first.info.album_id = 123
    first.extra_items = [Item(path=str(tmp_path / f"{n}.flac").encode()) for n in "ab"]
    answers["Discogs"] = [first]
    answers["MusicBrainz"] = [album_match(tmp_path, "MusicBrainz", "mb-1", 0.01)]
    found = matching._two_albums(first, {}, PARAMS, "Album", 0.04)
    assert calls == [["MusicBrainz"], ["MusicBrainz", "Discogs"]]
    assert found is not None and found["state"] == "sure"


def test_a_pick_asks_every_source(
    tmp_path: Path, asked: tuple[list[list[str]], dict[str, list[Any]]]
) -> None:
    calls, answers = asked
    answers["Discogs"] = [album_match(tmp_path, "Discogs", "123", 0.1)]
    pasted = {**PARAMS, "release": "https://www.discogs.com/release/123"}
    result = matching.pick("Album", pasted, None)  # type: ignore[arg-type]
    assert calls == [["MusicBrainz", "Discogs"]]
    assert result["state"] == "picked" and result["candidate"]["source"] == "Discogs"


LOADER = textwrap.dedent(
    """
    import json, sys
    from gexis_curator import matching

    class Slots:
        def slot(self, host, urgent=False): pass
        def answered(self, host, status, wait=None): pass

    sources = json.loads(sys.argv[1])
    try:
        matching.setup(Slots(), "test", sources)
    except matching.Failed as error:
        print(json.dumps({"failed": str(error)}))
        raise SystemExit(0)
    from beets import config, metadata_plugins
    every = [s.data_source for s in metadata_plugins.find_metadata_source_plugins()]
    with matching._asking(first=False) as others:
        found = [a.album for a in metadata_plugins.candidates([], "Harbour", "Afternoon", False)]
        names = [s.data_source for s in others]
    print(json.dumps({"every": every, "others": names, "found": found,
                      "token": config["fakesource"]["token"].get(),
                      "penalty": config["fakesource"]["data_source_mismatch_penalty"].get()}))
    """
)

FAKE_SOURCE = textwrap.dedent(
    """
    from beets.autotag.hooks import AlbumInfo, TrackInfo
    from beets.metadata_plugins import MetadataSourcePlugin

    class FakeSourcePlugin(MetadataSourcePlugin):
        def candidates(self, items, artist, album, va_likely):
            token = self.config["token"].get()
            yield AlbumInfo(tracks=[TrackInfo(title="Morning", track_id="t1", index=1)],
                            album=f"{album} from {token}", album_id="1", artist=artist,
                            data_source=self.data_source)
        def item_candidates(self, item, artist, title):
            return []
        def album_for_id(self, album_id):
            return None
        def track_for_id(self, track_id):
            return None
    """
)


def load(tmp_path: Path, sources: list[dict[str, Any]]) -> dict[str, Any]:
    env = {**os.environ, "BEETSDIR": str(tmp_path / "beets")}
    out = subprocess.run(
        [sys.executable, "-c", LOADER, json.dumps(sources)],
        capture_output=True,
        text=True,
        env=env,
        timeout=120,
        check=True,
    )
    return dict(json.loads(out.stdout.strip().splitlines()[-1]))


def test_a_source_from_a_plugin_folder_is_loaded_into_beets(tmp_path: Path) -> None:
    folder = tmp_path / "fake-source"
    folder.mkdir()
    (folder / "fakesource.py").write_text(FAKE_SOURCE)
    shown = load(
        tmp_path,
        [
            {
                "id": "fake-source",
                "name": "Fake source",
                "path": str(folder),
                "entry": "fakesource:FakeSourcePlugin",
                "settings": {"token": "its-token"},
            }
        ],
    )
    assert shown == {
        "every": ["MusicBrainz", "FakeSource"],
        "others": ["FakeSource"],
        "found": ["Afternoon from its-token"],
        "token": "its-token",
        "penalty": 0,
    }


def test_a_source_that_can_t_be_loaded_fails_the_album(tmp_path: Path) -> None:
    folder = tmp_path / "broken"
    folder.mkdir()
    (folder / "broken.py").write_text("raise ImportError('missing a library')\n")
    shown = load(
        tmp_path,
        [
            {
                "id": "broken",
                "name": "Broken",
                "path": str(folder),
                "entry": "broken:X",
                "settings": {},
            }
        ],
    )
    assert shown == {"failed": "The plugin Broken couldn't be loaded."}
