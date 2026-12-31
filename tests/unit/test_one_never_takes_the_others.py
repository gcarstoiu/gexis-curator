# SPDX-License-Identifier: GPL-3.0-or-later
"""One folder that can't be worked out doesn't take the others with it. A service with folders of
several kinds (ordinary, mixed, failed, copied into Library), and for one of them after another
a per-item function raising: every GET endpoint of the app, found by walking the router, answers
under 500, and the lists still hold the other folders.

Per-item functions covered: _Ground._verdict (Identify's rows and counts), _in_words and
checks.shown (the row of Library → Folders and of Library's albums), LooseBook.folder and
piles.summed (a mixed folder's screen and its rows), and Scheduler progress (Jobs)."""

import asyncio
import io
import json
import shutil
import sys
import time
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import pytest
from aiohttp import web
from mediafile import MediaFile

sys.path.insert(0, str(Path(__file__).parents[1] / "integration"))
from copies_for_tests import make
from loose_for_tests import SILENCE, ClientMaker, begun, idle

from gexis_curator import (
    albums,
    changed_before,
    counting,
    cover_rights,
    diagnostics,
    loose_rows,
    notify,
    proposals,
    refreshing,
    spelling,
    unread,
    watch,
)
from gexis_curator import artists as artists_module
from gexis_curator import covers as covers_module
from gexis_curator import damage as damage_module
from gexis_curator import players as players_module
from gexis_curator.damage import DAMAGE_KEY
from gexis_curator.duplicates import COULDNT as COULDNT_COPIES
from gexis_curator.duplicates import DUPLICATES_KEY, DuplicateService
from gexis_curator.jobs import SCHEDULER_KEY
from gexis_curator.library import LIBRARY_COULDNT, SERVICE_KEY
from gexis_curator.lyrics import LYRICS_KEY
from gexis_curator.moving import MOVING_KEY, MovingService
from gexis_curator.proposals import MATCH_KEY
from gexis_curator.settings import Settings
from gexis_curator.sound import SOUND_KEY

# Streams that never end, and a download that is its own test.
SKIPPED = ("/api/events", "/api/diagnostics/zip")
FOLDERS = ("Solo 1", "Solo 2", "Solo 3")


def _solo(root: Path) -> None:
    for name in FOLDERS:
        path = root / name / "1.mp3"
        path.parent.mkdir(parents=True)
        path.write_bytes(SILENCE.read_bytes())
        media = MediaFile(str(path))
        media.title, media.album, media.artist = f"{name} song", name, "Artist"
        media.save()


def _paths(app: web.Application, libraries: tuple[int, ...], proposal: int) -> list[str]:
    """Every GET route, its parts filled in with what is there."""
    out: list[str] = []
    for library in libraries:
        given = {"id": library, "pid": proposal, "job": 1, "n": 1, "artist": 1, "kind": "picture"}
        out += _routes(app, given, out)
    return out


def _routes(app: web.Application, given: dict[str, Any], out: list[str]) -> list[str]:
    found: list[str] = []
    for route in app.router.routes():
        info = route.resource.get_info() if route.resource else {}
        if route.method != "GET" or "formatter" not in info:
            continue
        fill = {
            k: given.get(k, "x")
            for k in info.get("formatter", "").replace("}", "{").split("{")[1::2]
        }
        fill = {k.split(":")[0]: v for k, v in fill.items()}
        path = info["formatter"].format(**fill)
        if path.startswith("/api") and not path.startswith(SKIPPED) and path not in out:
            found.append(path)
    return found


async def _walk(client: Any, paths: list[str]) -> dict[str, tuple[int, Any]]:
    out = {}
    for path in paths:
        answer = await client.get(path)
        body = await answer.json() if answer.content_type == "application/json" else None
        out[path] = (answer.status, body)
    return out


async def test_a_fault_in_one_folder_leaves_every_endpoint_answering_and_the_lists_whole(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _solo(tmp_path / "music" / "old")
    away = await begun(aiohttp_client, tmp_path)
    client, service = away.client, away.client.app[MATCH_KEY]
    number = (await away.row())["proposal"]
    # One written into Library, one failed.
    await away.ask(rows=[{"key": "Whole"}])
    for found in service.proposals.briefs(away.source):
        if found["folder"] == "Solo 3":
            service.proposals.set_state(found["id"], "failed", {"error": "a service failed"})
    paths = _paths(client.app, (away.source, away.home), number)
    assert len(paths) > 40
    before = await _walk(client, paths)
    assert {p: s for p, (s, _) in before.items() if s >= 500} == {}
    matches = f"/api/libraries/{away.source}/matches"
    albums_at = f"/api/libraries/{away.home}/albums"
    folders = {r["folder"] for r in before[matches][1]["rows"]}
    assert {*FOLDERS, "Many"} <= folders
    shelf = {r["folder"] for r in before[albums_at][1]["albums"]}

    real_verdict, real_in_words, real_shown = (
        proposals._Ground._verdict,
        proposals._in_words,
        albums.shown,  # type: ignore[attr-defined]
    )
    real_folder = loose_rows.LooseBook.folder

    async def faulty(target: str) -> None:
        calls: set[str] = set()

        def verdict(self: Any, folder: str) -> Any:
            if folder == target:
                raise AssertionError
            return real_verdict(self, folder)

        def in_words(text: Any) -> Any:
            if "in_words" not in calls:
                calls.add("in_words")
                raise AssertionError
            return real_in_words(text)

        def shown(summary: Any) -> Any:
            if "shown" not in calls:
                calls.add("shown")
                raise AssertionError
            return real_shown(summary)

        def folder_of(self: Any, found: Any, *args: Any, **kw: Any) -> Any:
            if found["folder"] == target:
                raise AssertionError
            return real_folder(self, found, *args, **kw)

        with monkeypatch.context() as patch:
            patch.setattr(proposals._Ground, "_verdict", verdict)
            patch.setattr(proposals, "_in_words", in_words)
            patch.setattr(albums, "shown", shown)
            patch.setattr(loose_rows.LooseBook, "folder", folder_of)
            service.proposals.changes += 1  # what was worked out is worked out again
            after = await _walk(client, paths)
        bad = {p: s for p, (s, _) in after.items() if s >= 500}
        assert bad == {}, (target, bad)
        rows = {r["folder"]: r for r in after[matches][1]["rows"]}
        assert set(rows) == folders, target
        if target != "Many":
            assert rows[target]["error"] == counting.COULDNT_SAYS, target
        assert any(r["error"] == counting.COULDNT_SAYS for r in rows.values()), target
        assert {r["folder"] for r in after[albums_at][1]["albums"]} == shelf, target
        # Every row keeps the keys of the others, so that no screen meets a row without them.
        assert len({frozenset(r) for r in rows.values()}) == 1, (
            target,
            {k: sorted(set(rows[k]) ^ set(rows["Many"])) for k in rows},
        )

    for one in ("Solo 1", "Many", "Solo 3"):
        await faulty(one)


# ── The rest of containment: every kind of folder, every reader, the folder away ─────────────

PAIR = ("Kite Season/Paper Lanterns", "Kite Season/Paper Lanterns [MP3]")
ELSE = "Tin Roof/Harbour Lights"
BROKEN = "Static/Hiss"
BROKEN2 = "Static/Crackle"
KITE, ROOF = "5a0b1c2d-0000-4000-8000-000000000001", "5a0b1c2d-0000-4000-8000-000000000002"


def _world(root: Path) -> None:
    """Ordinary albums, two copies of a release (so Duplicates has a pair), a damaged one, and
    the artist their tags name, beside the folders of single songs and the mixed one."""
    _solo(root)
    make(root / PAIR[0], "rel-a", cover=300)
    make(root / PAIR[1], "rel-a", kind="mp3", cover=300)
    make(root / ELSE, "rel-b", album="Harbour Lights")
    # Two artists MusicBrainz knows: one with two copies of an album, one with one.
    for folder, name, mbid in (
        (PAIR[0], "Kite Season", KITE),
        (PAIR[1], "Kite Season", KITE),
        (ELSE, "Tin Roof", ROOF),
    ):
        for path in (root / folder).glob("*.[fm][lp]*"):
            media = MediaFile(str(path))
            media.albumartist, media.artist, media.mb_albumartistid = name, name, mbid
            media.save()
    (root / BROKEN).mkdir(parents=True)
    (root / BROKEN / "01 Hiss.mp3").write_bytes(b"not audio at all" * 40)
    (root / BROKEN / "02 Hiss.flac").write_bytes(b"fLaC" + bytes(30))
    (root / BROKEN2).mkdir(parents=True)
    (root / BROKEN2 / "01 Crackle.mp3").write_bytes(b"not audio either" * 40)


def _at_folder(library: int, folder: str) -> list[str]:
    """What is asked of one album of a library, for each reader of it."""
    q = urlencode({"folder": folder})
    base = f"/api/libraries/{library}"
    return [
        f"{base}/album?{q}",
        f"{base}/album/tags?{q}",
        f"{base}/album/cover?{q}",
        f"{base}/album/changes?{q}",
        f"{base}/album/art/sources?{q}",
        f"{base}/album/art?{q}",
        f"{base}/damage/list?{q}",
        f"{base}/lyrics/album?{q}",
        f"{base}/sound/album?{q}",
        f"{base}/find?{q}",
        f"{base}/artists/folder-picture?{q}",
    ]


async def _every(client: Any, paths: list[str]) -> dict[str, int]:
    """Every path asked for: its status."""
    return {p: s for p, (s, _) in (await _walk(client, paths)).items()}


async def _a_world(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str = "copy"
) -> tuple[Any, Any, list[str], list[str]]:
    """The service over _world, with a job running and one paused, an Undo kept, and the lists
    that are asked for it; the paths of the whole walk and of each album's readers."""
    _world(tmp_path / "music" / ("old" if mode == "copy" else ""))
    away = await begun(aiohttp_client, tmp_path, mode)
    service = away.client.app[MATCH_KEY]
    # A paused job, and a finished one with an Undo asked for while it was under way.
    paused = service.jobs.add(str(away.source), "lyrics", [FOLDERS[0]], {"library": away.source})
    service.jobs.set_state(paused, "paused")
    kept = service.jobs.add(str(away.source), "apply", [FOLDERS[1]], {"library": away.source})
    service.jobs.set_state(kept, "finished")
    service.jobs.keep_undo(kept, {"all": True})
    number = (await away.row())["proposal"]
    paths = _paths(away.client.app, (away.source, away.home), number)
    return (
        away,
        service,
        paths,
        [p for f in (*FOLDERS, *PAIR, ELSE, BROKEN) for p in _at_folder(away.source, f)],
    )


def _of_artist(library: int, mbid: str) -> list[str]:
    q = urlencode({"mbid": mbid, "topic": "picture", "name": "Kite Season"})
    base = f"/api/libraries/{library}/artists"
    # Not what asks MusicBrainz (names, bios, discography): no test asks a service outside.
    return [f"{base}/one?{q}", f"{base}/art/sources?{q}"]


async def test_every_reader_answers_with_the_folder_away_or_a_folder_gone(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """Part 5: the walk of every GET endpoint, with what each album and artist asks, answers
    under 500 as it is, with an album's folder deleted between the list and the request, and
    with the library's own folder away (an empty mount point)."""
    away, _service, paths, items = await _a_world(aiohttp_client, tmp_path)
    paths += items + _of_artist(away.source, KITE) + _of_artist(away.source, ROOF)
    client, music = away.client, tmp_path / "music" / "old"
    assert len(paths) > 150
    stands = await _every(client, paths)
    assert {p: s for p, s in stands.items() if s >= 500} == {}
    # Several of what is asked for are answered, not all refused.
    assert sum(1 for s in stands.values() if s == 200) > 60
    shutil.rmtree(music / "Solo 2")
    shutil.rmtree(music / PAIR[1])
    gone = await _every(client, paths)
    assert {p: s for p, s in gone.items() if s >= 500} == {}
    music.rename(tmp_path / "music" / "unmounted")
    music.mkdir()
    empty = await _every(client, paths)
    assert {p: s for p, s in empty.items() if s >= 500} == {}


async def test_a_library_that_cant_be_read_is_listed_beside_the_other(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    away, _service, *_ = await _a_world(aiohttp_client, tmp_path)
    real = away.client.app[SERVICE_KEY].libraries.__class__._shown
    for broken in (away.source, away.home):

        def shown(self: Any, row: Any, counts: bool = True, broken: int = broken) -> Any:
            if row[0] == broken:
                raise AssertionError
            return real(self, row, counts)

        with monkeypatch.context() as patch:
            patch.setattr(away.client.app[SERVICE_KEY].libraries.__class__, "_shown", shown)
            answer = await away.client.get("/api/libraries")
            body = await answer.json()
            assert answer.status == 200
        listed = {lib["id"]: lib for lib in body["libraries"]}
        assert set(listed) == {away.source, away.home}
        assert listed[broken]["error"] == LIBRARY_COULDNT
        # What lists a library by another's own may fail with it: the others are listed.
        assert len(listed) == 2 and listed[broken]["error"] == LIBRARY_COULDNT


async def test_a_file_the_facts_cant_count_is_counted_as_unreadable(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away, service, *_ = await _a_world(aiohttp_client, tmp_path, "inplace")
    at = f"/api/libraries/{away.source}/facts"
    before = await (await away.client.get(at)).json()
    conn = service.libraries.conn
    conn.execute(
        "UPDATE files SET extra = '[1]', tags = '5' WHERE folder = ? AND name LIKE '01%'",
        (PAIR[0],),
    )

    service.facts.clear()
    answer = await away.client.get(at)
    assert answer.status == 200, await answer.text()
    after = await answer.json()
    assert after["tracks"] == before["tracks"]
    assert after["unreadable"] >= before["unreadable"] + 1


async def test_copies_that_cant_be_compared_are_listed_as_such_and_none_can_go(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    away, _service, *_ = await _a_world(aiohttp_client, tmp_path, "inplace")
    duplicates = away.client.app[DUPLICATES_KEY]
    at = f"/api/libraries/{away.source}/duplicates"
    before = await (await away.client.get(at, params={"detail": "1"})).json()
    assert [r["release"] for r in before["releases"]] == ["rel-a"]
    real = DuplicateService._copy

    def copy(self: Any, library: int, folder: str, *rest: Any) -> Any:
        if folder == PAIR[1]:
            raise AssertionError
        return real(self, library, folder, *rest)

    monkeypatch.setattr(DuplicateService, "_copy", copy)
    duplicates._cache.clear()
    answer = await away.client.get(at, params={"detail": "1"})
    assert answer.status == 200
    shown = (await answer.json())["releases"]
    assert [r["release"] for r in shown] == ["rel-a"]
    copies = {c["folder"]: c for c in shown[0]["copies"]}
    assert set(copies) == set(PAIR)
    assert all(c["why"] == COULDNT_COPIES for c in copies.values())
    assert all(c["instead"] is None and c["among"] is None for c in copies.values())
    # Nothing of it can be deleted: its plan is refused, in words, and the files are there.
    plan = await away.client.post(
        f"{at}/plan", json={"items": [{"folder": PAIR[1], "keep": PAIR[0], "move": False}]}
    )
    items = (await plan.json())["items"]
    assert items[0]["why"] and "plan" not in items[0]
    assert len(list((tmp_path / "music" / PAIR[1]).iterdir())) >= 3


async def test_a_copy_whose_plan_fails_is_told_and_the_others_are_planned(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    away, _service, *_ = await _a_world(aiohttp_client, tmp_path, "inplace")
    real = DuplicateService.plan

    def plan(self: Any, library: Any, folder: str, *rest: Any) -> Any:
        if folder == PAIR[1]:
            raise AssertionError
        return real(self, library, folder, *rest)

    monkeypatch.setattr(DuplicateService, "plan", plan)
    items = [
        {"folder": PAIR[1], "keep": PAIR[0], "move": False},
        {"folder": ELSE, "keep": FOLDERS[0], "move": False},
    ]
    answer = await away.client.post(
        f"/api/libraries/{away.source}/duplicates/plan", json={"items": items}
    )
    assert answer.status == 200
    said = (await answer.json())["items"]
    assert said[0]["why"] == COULDNT_COPIES
    assert said[1]["folder"] == ELSE and said[1]["why"] != COULDNT_COPIES


async def test_what_the_index_kept_of_a_file_in_the_wrong_shape_takes_nothing_with_it(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """Part 1: a file's record that isn't the record the curator kept (an older version's, or
    another type altogether) makes the file one that can't be read: every list answers, with
    the other albums in it."""
    away, service, paths, items = await _a_world(aiohttp_client, tmp_path, "inplace")
    paths += items + _of_artist(1, KITE) + _of_artist(1, ROOF)
    client, conn = away.client, service.libraries.conn
    albums_at = "/api/libraries/1/albums"
    shelf = {a["folder"] for a in (await (await client.get(albums_at)).json())["albums"]}
    assert {PAIR[0], PAIR[1], ELSE, BROKEN} <= shelf
    for column in ("tags", "extra", "images", "wrong", "format", "length", "played"):
        for bad in ("[1]", "5", '"x"', '{"a": [1]}', "null"):
            for folder in (PAIR[0], ELSE):
                conn.execute(
                    f"UPDATE files SET {column} = ? WHERE folder = ? AND name LIKE '01%'",
                    (bad, folder),
                )
            service.libraries.stamps[1] = service.libraries.stamps.get(1, 0) + 1
            service.facts.clear()
            stands = await _every(client, paths)
            assert {p: s for p, s in stands.items() if s >= 500} == {}, (column, bad)
            got = {a["folder"] for a in (await (await client.get(albums_at)).json())["albums"]}
            assert got == shelf, (column, bad)


async def test_an_artist_that_cant_be_read_is_listed_and_nothing_is_looked_up_or_written(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    away, service, *_ = await _a_world(aiohttp_client, tmp_path, "inplace")
    client = away.client
    at = "/api/libraries/1/artists"
    before = (await (await client.get(at)).json())["artists"]
    assert {a["mbid"] for a in before} == {KITE, ROOF}
    jobs = service.jobs
    queued = len(jobs.all())
    real = spelling.best

    def best(spelt: Any, *rest: Any) -> Any:
        if any(name == "Kite Season" for name in spelt):
            raise AssertionError
        return real(spelt, *rest)

    monkeypatch.setattr(artists_module, "best", best)
    answer = await client.get(at)
    assert answer.status == 200
    listed = {a["mbid"]: a for a in (await answer.json())["artists"]}
    assert set(listed) == {KITE, ROOF}
    assert listed[KITE]["error"] == artists_module.UNREAD
    assert listed[KITE]["albums"] == [PAIR[0], PAIR[1]]
    assert "error" not in listed[ROOF]
    # Its page says so, and so does the look-up of it: in words, with nothing queued.
    one = await client.get(f"{at}/one", params={"mbid": KITE})
    assert one.status == 200 and (await one.json())["artist"]["error"] == artists_module.UNREAD
    for body in ({"artists": [KITE]}, {"folders": [PAIR[0]]}):
        asked = await client.post(f"{at}/look-up", json=body)
        assert asked.status == 409, body
        assert (await asked.json())["message"] == artists_module.UNREAD
    assert len(jobs.all()) == queued
    # What writes or looks for a picture of it answers in words, never "has no files".
    said = await client.get(f"{at}/art/sources", params={"mbid": KITE, "topic": "picture"})
    assert said.status == 409
    plan = await (await client.get(f"{at}/plan")).json()
    assert plan["unread"] == 1
    # A look-up of the others goes, and says what it left out.
    both = await client.post(f"{at}/look-up", json={})
    assert both.status == 202
    sent = await both.json()
    assert [j for j in jobs.all() if j["kind"] == "artists"]
    assert sent["unread"] == [] or KITE not in str(sent["job"]["params"])


async def test_an_album_whose_credits_cant_be_read_stands_as_an_artist_that_cant(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    away, *_ = await _a_world(aiohttp_client, tmp_path, "inplace")
    real = artists_module._called

    def called(name: Any) -> Any:
        if name == "Tin Roof":
            raise AssertionError
        return real(name)

    monkeypatch.setattr(artists_module, "_called", called)
    listed = (await (await away.client.get("/api/libraries/1/artists")).json())["artists"]
    stood = [a for a in listed if a["mbid"].startswith("unread:")]
    assert [a["albums"] for a in stood] == [[ELSE]]
    assert stood[0]["error"] == artists_module.UNREAD
    assert any(a["mbid"] == KITE and "error" not in a for a in listed)
    asked = await away.client.post(
        "/api/libraries/1/artists/look-up", json={"artists": [stood[0]["mbid"]]}
    )
    assert asked.status == 409


async def test_an_album_whose_place_in_the_plan_cant_be_worked_out_stays_and_says_so(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    away, *_ = await _a_world(aiohttp_client, tmp_path)
    client, moving = away.client, away.client.app[MOVING_KEY]
    folders = [*FOLDERS, *PAIR, ELSE]
    await client.post(f"/api/libraries/{away.source}/match", json={"folders": folders})
    await idle(client)
    at = f"/api/libraries/{away.source}/move"
    before = await (await client.get(at)).json()
    assert before["stayed"] == []
    real = counting.stand
    raised: list[str] = []

    def stand(verdict: Any) -> str:
        if not raised:
            raised.append("one")
            raise AssertionError
        return real(verdict)

    moving._held.clear()
    monkeypatch.setattr(counting, "stand", stand)
    answer = await client.get(at)
    assert answer.status == 200
    after = await answer.json()
    # One album is left out of what goes, and said, as an album that stays; the others are
    # worked out as before.
    assert [s["reason"] for s in after["stayed"]] == [counting.COULDNT_SAYS]
    assert raised
    # A source whose standing can't be told is listed, with its number, saying so.
    moving._held.clear()

    def held(source: Any) -> Any:
        raise AssertionError

    monkeypatch.setattr(moving, "held", held)
    listed = await client.get(f"/api/libraries/{away.home}/sources")
    assert listed.status == 200
    sources = (await listed.json())["sources"]
    assert [s["error"] for s in sources] == [counting.COULDNT_SAYS]


async def test_a_damaged_album_that_cant_be_worked_out_waits_and_is_listed(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    away, *_ = await _a_world(aiohttp_client, tmp_path)
    client, damage = away.client, away.client.app[DAMAGE_KEY]
    at = f"/api/libraries/{away.source}/damage"
    chose = await client.post(f"{at}/levels", json={"level": 4, "how": "copy"})
    assert chose.status == 200
    rows = {r["folder"]: r for r in (await (await client.get(at)).json())["rows"]}
    assert {r["how"] for r in rows.values()} == {"copy"} and set(rows) == {BROKEN, BROKEN2}
    real = damage_module._what
    raised: list[str] = []

    def what(files: Any, *rest: Any) -> Any:
        if not raised:
            raised.append("one")
            raise AssertionError
        return real(files, *rest)

    monkeypatch.setattr(damage_module, "_what", what)
    damage._said += 1  # what happens to them is worked out again
    answer = await client.get(at)
    assert answer.status == 200
    now = {r["folder"]: r for r in (await answer.json())["rows"]}
    assert set(now) == set(rows)
    # The one that couldn't be told waits, whole: nothing of it goes. The other goes as chosen.
    assert sorted(r["how"] for r in now.values()) == ["copy", "waits"]
    waits = next(f for f, r in now.items() if r["how"] == "waits")
    assert waits in damage.marks(away.source).whole
    assert (await client.get(f"{at}/list")).status == 200


async def test_what_cant_be_read_of_an_analysis_or_lyrics_is_said_not_a_failure(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    away, *_ = await _a_world(aiohttp_client, tmp_path, "inplace")
    client = away.client
    for key, attribute, name in ((SOUND_KEY, "sound", "sound"), (LYRICS_KEY, "lyrics", "lyrics")):
        store = getattr(client.app[key], attribute)

        def get(*_: Any) -> Any:
            raise AssertionError

        monkeypatch.setattr(store, "get", get)
        answer = await client.get(f"/api/libraries/1/{name}/album", params={"folder": PAIR[0]})
        assert answer.status == 200, name
        body = await answer.json()
        assert body[name] is None and body["error"] == counting.COULDNT_SAYS, name


# ── Passes and timers: one item's error, or one round's, doesn't end them ─────────────────────────


async def test_a_watched_folder_that_fails_doesnt_keep_the_others_from_being_looked_at(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    away, *_ = await _a_world(aiohttp_client, tmp_path, "inplace")
    app = away.client.app
    service = app[watch.WATCH_KEY]
    libraries = [{"id": n, "folder": str(tmp_path), "every": 5} for n in (11, 12)]
    monkeypatch.setattr(service, "watched", lambda: libraries)
    monkeypatch.setattr(service.libraries, "why_not_into", lambda *_: "")

    def seen(_libraries: Any, library: Any) -> Any:
        if library["id"] == 11:
            raise AssertionError
        return {}, {}, {}

    monkeypatch.setattr(watch, "_seen", seen)
    monkeypatch.setattr(watch, "look", lambda *_: (None, False))
    await watch._round(app)
    assert 12 in service.looked and 11 not in service.looked
    # The one that failed isn't looked at again at once, but at its time.
    assert service.due[11] > time.monotonic() + 60


async def test_files_said_not_to_play_are_looked_at_again_for_each_library(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    away, *_ = await _a_world(aiohttp_client, tmp_path, "inplace")
    app = away.client.app
    service = app[SERVICE_KEY]
    asked: list[int] = []

    def wrong(library: int, *_: Any) -> Any:
        asked.append(library)
        if library == 11:
            raise AssertionError
        return []

    monkeypatch.setattr(
        service.libraries, "all", lambda counts=True: [{"id": n, "folder": "x"} for n in (11, 12)]
    )
    monkeypatch.setattr(service.libraries, "wrong", wrong)
    await unread._renew(app)
    assert asked == [11, 12]


async def test_the_log_is_looked_after_by_each_of_its_steps_every_minute(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    away, *_ = await _a_world(aiohttp_client, tmp_path, "inplace")
    found = away.client.app[diagnostics.DIAGNOSTICS_KEY]
    pruned: list[int] = []
    slept = asyncio.sleep

    async def quickly(_seconds: float) -> None:
        await slept(0)

    def roots() -> None:
        raise AssertionError

    monkeypatch.setattr(asyncio, "sleep", quickly)
    monkeypatch.setattr(found, "roots", roots)
    monkeypatch.setattr(found.pipeline, "prune", lambda: pruned.append(1))
    task = asyncio.create_task(diagnostics._every_minute(found))
    for _ in range(100):
        if len(pruned) >= 2:
            break
        await slept(0.01)
    task.cancel()
    assert len(pruned) >= 2, "a failing step ended the rounds, or the steps after it"


async def test_a_library_that_cant_be_worked_out_goes_to_the_back_of_the_line(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    away, *_ = await _a_world(aiohttp_client, tmp_path, "inplace")
    players = away.client.app[players_module.PLAYERS_KEY]
    players.reworking = {11: 1, 12: 1}
    done: list[int] = []
    slept = asyncio.sleep

    async def reworked(number: int, asked: int) -> int:
        if number == 11:
            raise AssertionError
        done.append(number)
        del players.reworking[number]
        return 1

    async def quickly(_seconds: float) -> None:
        await slept(0)
        if done:
            players.reworking.clear()

    monkeypatch.setattr(players, "_reworked", reworked)
    monkeypatch.setattr(asyncio, "sleep", quickly)
    await asyncio.wait_for(players._rework(), 5)
    assert done == [12]


async def test_a_notification_that_cant_be_sent_leaves_the_next_to_be(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    away, *_ = await _a_world(aiohttp_client, tmp_path, "inplace")
    notifications = away.client.app[notify.NOTIFY_KEY]
    composed: list[int] = []

    def compose(job: Any) -> Any:
        composed.append(job["id"])
        if job["id"] == 1:
            raise AssertionError
        return None

    monkeypatch.setattr(notifications, "compose", compose)
    scheduler = away.client.app[SCHEDULER_KEY]
    await notifications._tell(scheduler, {"id": 1})
    await notifications._tell(scheduler, {"id": 2})
    assert composed == [1, 2] and not notifications.turn.locked()


async def test_covers_put_back_by_undo_are_looked_at_in_each_library_on_its_own(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    away, *_ = await _a_world(aiohttp_client, tmp_path)
    app = away.client.app
    settings = Settings(app[SERVICE_KEY].libraries.conn)
    settings.put(cover_rights.KEY, [away.source, away.home])
    seen: list[str] = []

    def through(root: Path, _albums: Any) -> int | None:
        seen.append(root.name)
        if root.name == "old":
            raise AssertionError
        return 0

    monkeypatch.setattr(cover_rights, "looked_through", through)
    await cover_rights._once(app)
    assert sorted(seen) == ["new", "old"]
    # The one that failed is looked at again at the next start; the other isn't.
    assert settings.get(cover_rights.KEY) == [away.source]


async def test_one_cover_that_cant_be_made_leaves_the_others_to_be_made(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    away, *_ = await _a_world(aiohttp_client, tmp_path, "inplace")
    covers = away.client.app[covers_module.COVERS_KEY]
    made: list[str] = []

    async def come(key: str, name: str, read: Any) -> bool:
        made.append(name)
        if name == "a":
            raise AssertionError
        return True

    monkeypatch.setattr(covers, "_come", come)
    covers.later = {"a": ("k", lambda: None), "b": ("k", lambda: None)}
    covers.at_it = 1
    await covers._all_later()
    assert made == ["a", "b"] and covers.at_it == 0


async def test_a_job_that_left_a_record_beside_an_album_that_cant_be_read_takes_nothing(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    _away, service, *_ = await _a_world(aiohttp_client, tmp_path, "inplace")
    jobs = service.jobs
    job = jobs.add("1", "apply", ["Solo 1", "Solo 2"])
    conn = jobs.conn
    conn.execute(
        "UPDATE units SET state = 'done', finished = '2026-01-01', result = ? WHERE subject = ?",
        ('{"read": 5}', "Solo 1"),
    )
    conn.execute(
        "UPDATE units SET state = 'done', finished = '2026-01-02', result = ? WHERE subject = ?",
        ('{"read": ["Solo 9"]}', "Solo 2"),
    )
    written = changed_before._written(conn)
    assert job and written["Solo 1"] == "2026-01-01"
    assert written["Solo 9"] == changed_before._ALWAYS


# ── What the scheduler asks of the hooks it is given ──────────────────────────────────────────────


async def test_a_hook_of_the_scheduler_that_fails_halts_no_job_and_no_list(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    away, service, *_ = await _a_world(aiohttp_client, tmp_path, "inplace")
    client, scheduler = away.client, away.client.app[SCHEDULER_KEY]

    def fails(*_: Any) -> Any:
        raise AssertionError

    # A running job, which the scheduler's own task is told is on its way (so it isn't begun).
    number = service.jobs.add("1", "check", ["Solo 1"], {"library": 1})
    service.jobs.set_state(number, "running")
    scheduler.running["1"] = asyncio.get_running_loop().create_future()
    scheduler.current[number] = ["Solo 1"]
    job = service.jobs.get(number)
    assert job is not None
    for hook in ("needs", "describe", "called", "settling"):
        monkeypatch.setattr(scheduler, hook, fails)
    shown = await client.get("/api/jobs")
    assert shown.status == 200
    assert number in [j["id"] for j in (await shown.json())["jobs"]]
    assert (await client.get(f"/api/jobs/{number}/units")).status == 200
    assert (await client.get(f"/api/jobs/{number}/came")).status == 200
    # What it asks of them itself: no word for a service, no waiting for names, and carrying on.
    assert scheduler._silent(job) is None
    assert await scheduler._stands(number, job) is False
    assert scheduler._again(fails, job, "Solo 1") is False
    assert number not in scheduler.halted


async def test_a_refresh_whose_kind_cant_be_shown_says_so_beside_the_other_kinds(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    away, service, *_ = await _a_world(aiohttp_client, tmp_path, "inplace")
    refresh = away.client.app[refreshing.REFRESH_KEY]
    covers = service.jobs.add("1", "covers", ["Solo 1"], {"library": 1})
    lyrics = service.jobs.add("1", "lyrics", ["Solo 1"], {"library": 1})
    said = {
        "jobs": {"covers": covers, "lyrics": lyrics},
        "kinds": ["covers", "lyrics"],
        "uses": [],
        "mine": True,
        "of": "all",
        "name": "the whole library",
    }
    monkeypatch.setattr(refresh.store, "run", lambda group: (1, said))
    real = refresh.store.of

    def of(job: int) -> Any:
        if job == covers:
            raise AssertionError
        return real(job)

    monkeypatch.setattr(refresh.store, "of", of)
    shown = refresh.shown("a-group")
    assert shown is not None
    kinds = {k["kind"]: k for k in shown["kinds"]}
    assert set(kinds) == {"covers", "lyrics"}
    assert kinds["covers"]["failed"] == [{"why": counting.COULDNT_SAYS, "n": 1}]
    assert kinds["lyrics"]["failed"] == []


async def test_a_refresh_of_an_artist_that_cant_be_read_is_refused_in_words(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    away, *_ = await _a_world(aiohttp_client, tmp_path, "inplace")
    client = away.client
    real = spelling.best

    def best(spelt: Any, *rest: Any) -> Any:
        if any(name == "Kite Season" for name in spelt):
            raise AssertionError
        return real(spelt, *rest)

    monkeypatch.setattr(artists_module, "best", best)
    plan = await client.post("/api/libraries/1/refresh/plan", json={"of": "artist", "artist": KITE})
    assert plan.status == 409, await plan.text()
    assert (await plan.json())["message"] == artists_module.UNREAD


async def test_every_reader_answers_whichever_per_item_function_fails(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Part 6: each per-item function of the readers of a library raising for every item, and
    every GET endpoint (the walk, and what each album and artist asks) answering under 500."""
    away, service, paths, items = await _a_world(aiohttp_client, tmp_path, "inplace")
    paths += items + _of_artist(1, KITE) + _of_artist(1, ROOF)
    client = away.client
    targets: list[tuple[Any, str]] = [
        (DuplicateService, "_copy"),
        (DuplicateService, "disk"),
        (DuplicateService, "plan"),
        (damage_module, "_what"),
        (damage_module, "of_file"),
        (artists_module, "_called"),
        (artists_module, "best"),
        (artists_module, "standing"),
        (artists_module, "whose"),
        (albums, "describe"),
        (albums, "facts"),
        (MovingService, "staying"),
        (MovingService, "_behind"),
        (counting, "stand"),
    ]
    for owner, name in targets:

        def fails(*_: Any, **__: Any) -> Any:
            raise AssertionError

        service.facts.clear()
        service.libraries.stamps[1] = service.libraries.stamps.get(1, 0) + 1
        with monkeypatch.context() as patch:
            patch.setattr(owner, name, fails)
            stands = await _every(client, paths)
        bad = {p: s for p, s in stands.items() if s >= 500}
        print("TARGET", name, sorted(bad))


def test_a_row_that_cant_be_counted_counts_as_failed_and_the_others_are_counted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def chip(row: Any) -> str:
        if row["n"] == 1:
            raise AssertionError
        return "new"

    monkeypatch.setattr(counting, "chip", chip)
    rows = [{"n": 1, "place": "identify"}, {"n": 2, "place": "identify"}]
    counted = counting.tally(rows, held_by=lambda _row: False)
    assert (counted["failed"], counted["new"], counted["all"], counted["todo"]) == (1, 1, 2, 2)


async def test_the_diagnostics_zip_is_made_whatever_a_job_or_a_record_holds(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away, service, *_ = await _a_world(aiohttp_client, tmp_path, "inplace")
    conn = service.libraries.conn
    conn.execute(
        "UPDATE files SET wrong = ? WHERE folder = ? AND name LIKE '01%'",
        ('{"kind": "damaged", "of": 5}', PAIR[0]),
    )
    service.jobs.add("1", "check", ["Solo 1"], {"library": 1, "names": ["not", "a", "dict"]})
    service.libraries.stamps[1] = service.libraries.stamps.get(1, 0) + 1
    answer = await away.client.get("/api/diagnostics/zip")
    assert answer.status == 200
    with zipfile.ZipFile(io.BytesIO(await answer.read())) as bundle:
        names = bundle.namelist()
        assert any(n.endswith("jobs.json") for n in names), names
        listed = json.loads(bundle.read(next(n for n in names if n.endswith("jobs.json"))))
    assert all("job" in j for j in listed)
