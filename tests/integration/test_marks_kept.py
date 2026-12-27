# SPDX-License-Identifier: GPL-3.0-or-later
"""What the user said of files that don't play, as they change on the disk: left as they are,
they stay so while the same is wrong with them; one repaired is its album's again; and files
wrongly said not to play by an earlier version are looked at again, and no others."""

import json
import re
import shutil
import sqlite3
from pathlib import Path
from typing import Any

import pytest
import sounds_for_tests as made
from mediafile import MediaFile
from test_health import WHOLE, albums, damaged, listed, track
from test_health import wrong as counted
from test_unread import BROKEN, Client, ClientMaker, album, posted, rows, said, service

from gexis_curator import library, plays, unread, watch
from gexis_curator.db import SCHEMA, open_database
from gexis_curator.library import SERVICE_KEY, Libraries
from gexis_curator.listing import walk

CLOSED = made.closed((made.SILENCE / "silence.wv").read_bytes())


async def leave(client: Client, folder: str, name: str) -> None:
    body = {"folder": folder, "name": name, "ignore": True}
    assert (await posted(client, "/api/libraries/1/leave", body))[0] == 200


async def left(client: Client) -> dict[str, bool]:
    files = (await said(client, "/api/libraries/1/album?folder=Band/Tide"))["files"]
    return {f["name"]: f["ignored"] for f in files}


def retagged(path: Path) -> None:
    """Another program changes its genre."""
    media = MediaFile(str(path))
    media.genre = "Folk, and a good deal of it"
    media.save()


async def test_left_as_it_is_whatever_another_program_writes(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    folder = tmp_path / "share" / "old" / "Band" / "Tide"
    track(folder / "01.mp3", 1, WHOLE)
    track(folder / "02.mp3", 2, made.mp3(70))
    data = (folder / "02.mp3").read_bytes()
    (folder / "02.mp3").write_bytes(data[: len(data) // 2])
    track(folder / "03.mp3", 3, damaged())
    client = await service(aiohttp_client, tmp_path, "inplace")
    await posted(client, "/api/libraries/1/health", {"folders": ["Band/Tide"]})
    assert set(await listed(client)) == {"Band/Tide/02.mp3", "Band/Tide/03.mp3"}
    for name in ("02.mp3", "03.mp3"):
        await leave(client, "Band/Tide", name)
    for name in ("02.mp3", "03.mp3"):
        retagged(folder / name)
    await posted(client, "/api/libraries/1/scan", {})
    assert await listed(client) == {}
    # Nor does playing them whole again bring them back.
    await posted(client, "/api/libraries/1/health", {"folders": ["Band/Tide"]})
    assert await listed(client) == {}
    # Something else is wrong with one now: that is told.
    (folder / "02.mp3").write_bytes(data[: len(data) // 4])
    await posted(client, "/api/libraries/1/scan", {})
    assert await listed(client) == {"Band/Tide/02.mp3": "Stops early: 0:17 of 1:10 are there."}


async def test_a_file_repaired_belongs_to_its_album_again(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    folder = tmp_path / "share" / "old" / "Band" / "Tide"
    album(folder, "Tide", "rel-1")
    for name in ("03 zeros.mp3", "04 empty.mp3"):
        (folder / name).write_bytes(BROKEN[name][0])
    client = await service(aiohttp_client, tmp_path, "inplace")
    for name in ("03 zeros.mp3", "04 empty.mp3"):
        await leave(client, "Band/Tide", name)
    # Checked with nothing changed, or with another fault, they are left as before.
    (folder / "04 empty.mp3").write_bytes(BROKEN["05 page.mp3"][0])
    await posted(client, "/api/libraries/1/scan", {})
    assert [n for n, off in (await left(client)).items() if off] == [
        "03 zeros.mp3",
        "04 empty.mp3",
    ]
    (folder / "03 zeros.mp3").write_bytes((folder / "01 Song 1.mp3").read_bytes())
    await posted(client, "/api/libraries/1/scan", {})
    assert [n for n, off in (await left(client)).items() if off] == ["04 empty.mp3"]


async def test_a_file_only_left_for_quarantine_goes_by_what_is_wrong_with_it(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """One that stops early, copied into quarantine from a folder never changed, can be read:
    that alone doesn't bring it back."""
    folder = tmp_path / "share" / "old" / "Band" / "Tide"
    track(folder / "01.mp3", 1, WHOLE)
    track(folder / "02.mp3", 2, made.mp3(70))
    data = (folder / "02.mp3").read_bytes()
    (folder / "02.mp3").write_bytes(data[: len(data) // 2])
    client = await service(aiohttp_client, tmp_path, "copy")
    found = (await said(client, "/api/libraries/1/unreadable"))["files"]
    await posted(client, "/api/libraries/1/quarantine", {"files": found})
    retagged(folder / "02.mp3")
    await posted(client, "/api/libraries/1/scan", {})
    assert await left(client) == {"01.mp3": False, "02.mp3": True}
    (folder / "02.mp3").write_bytes(data)
    await posted(client, "/api/libraries/1/scan", {})
    assert await left(client) == {"01.mp3": False, "02.mp3": False}


def _rc31(path: Path, rows: list[tuple[str, str, str | None]]) -> None:
    """A database as release candidate 31 left it, with these files: name, what is said to be
    wrong with it, and when it was played whole."""
    conn = sqlite3.connect(path, isolation_level=None)
    for statements in SCHEMA[:33]:
        for statement in statements:
            conn.execute(statement)
    conn.execute("PRAGMA user_version = 33")
    conn.execute(
        "INSERT INTO libraries (name, folder, mode, players, created)"
        " VALUES ('Music', ?, 'inplace', '[]', 'x')",
        (str(path.parent / "music"),),
    )
    conn.execute("INSERT INTO folders (library_id, folder) VALUES (1, 'A')")
    for name, wrong, played in rows:
        stat = (path.parent / "music" / "A" / name).stat()
        conn.execute(
            "INSERT INTO files (library_id, folder, name, size, mtime_ns, format, length, tags,"
            " images, front, read_at, read_v, wrong, played)"
            " VALUES (1, 'A', ?, ?, ?, 'x', 20, '{}', 0, 0, 'then', 6, ?, ?)",
            (name, stat.st_size, stat.st_mtime_ns, wrong or None, played),
        )
    conn.close()


async def test_wavpack_files_said_to_stop_early_are_looked_at_again(tmp_path: Path) -> None:
    folder = tmp_path / "music" / "A"
    folder.mkdir(parents=True)
    short = made.wavpack(20)[: 532 * 12]
    for name, data in (("1.wv", CLOSED), ("2.WV", CLOSED), ("3.wv", short), ("4.wv", CLOSED)):
        (folder / name).write_bytes(data)
    (folder / "5.mp3").write_bytes(made.mp3(20)[:9000])
    said_then = '{"kind": "short", "why": "Stops early: 0:00 of 0:20 are there."%s}'
    stops = plays.ends(folder / "3.wv", MediaFile(str(folder / "3.wv")).length)
    assert stops is not None and stops["kind"] == "short"
    truly = json.dumps({**stops, "left": True})
    _rc31(
        tmp_path / "curator.db",
        [
            ("1.wv", said_then % "", None),
            ("2.WV", said_then % ', "left": true', "2026-12-20T00:00:00+00:00"),
            ("3.wv", truly, "2026-12-20T00:00:00+00:00"),
            ("4.wv", "", "2026-12-20T00:00:00+00:00"),
            ("5.mp3", '{"kind": "short", "why": "Stops early."}', None),
        ],
    )
    libraries = Libraries(open_database(tmp_path / "curator.db"))
    assert libraries.plan(1, walk(tmp_path / "music")) == ["A"]
    # The MP3 since schema 37.
    assert libraries.stale(1, "A") == {"1.wv", "2.WV", "3.wv", "5.mp3"}
    # Not known to be faulty until then: Duplicates doesn't go by it.
    [found] = libraries.albums(1)
    assert {f["name"]: f["looked"] for f in found["files"]} == {
        "1.wv": False,
        "2.WV": False,
        "3.wv": False,
        "4.wv": True,
        "5.mp3": False,
    }
    from gexis_curator.scan import read_folder

    params = {"root": str(tmp_path / "music"), "known": libraries.indexed(1, "A")}
    params["stale"] = sorted(libraries.stale(1, "A"))
    read: list[dict[str, Any]] = read_folder("A", params, None)["files"]  # type: ignore[arg-type]
    libraries.keep(1, "A", read)
    [found] = libraries.albums(1)
    wrong = {f["name"]: f["wrong"] for f in found["files"]}
    assert (wrong["1.wv"], wrong["2.WV"], wrong["4.wv"]) == (None, None, None)
    assert wrong["3.wv"] == {**stops, "left": True}
    assert wrong["5.mp3"]["why"] == "Stops early: 0:02 of 0:20 are there."
    assert libraries.plan(1, walk(tmp_path / "music")) == []


async def test_files_said_not_to_play_are_looked_at_again_after_an_update(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """By itself as the service starts, and only what was judged by its beginning and end; until
    then nothing is said of them (rc.33 findings)."""
    folder = tmp_path / "share" / "old" / "Band" / "Tide"
    for n in range(1, 6):
        track(folder / f"0{n}.mp3", n, WHOLE)
    data = (folder / "02.mp3").read_bytes()
    (folder / "02.mp3").write_bytes(data[: len(data) // 2])
    client = await service(aiohttp_client, tmp_path, "inplace")
    short = "Stops early: 0:30 of 1:00 are there."
    assert await listed(client) == {"Band/Tide/02.mp3": short}
    inside = {"kind": "damaged", "why": "Damaged 0:40 into it: players skip there, or stop."}
    before = {
        "01.mp3": ({"kind": "short", "why": "Stops early: 0:50 of 1:00 are there."}, None),
        "02.mp3": ({"kind": "short", "why": short}, None),
        "03.mp3": ({"kind": "open", "why": "Can’t be opened."}, None),
        "04.mp3": (inside | {"at": 40}, "2026-12-27T10:00:00+00:00"),
        "05.mp3": ({"kind": "checksum", "why": "Plays, but"}, "2026-12-27T10:00:00+00:00"),
    }
    conn = client.app[SERVICE_KEY].libraries.conn
    for name, (wrong, played) in before.items():
        conn.execute(
            "UPDATE files SET wrong = ?, played = ? WHERE name = ?",
            (json.dumps(wrong), played, name),
        )
    for statement in (*SCHEMA[36], *SCHEMA[37]):
        conn.execute(statement)
    client.app[SERVICE_KEY].libraries.touched(1, shape=False)
    told_now = {"Band/Tide/04.mp3": inside["why"]}
    assert (await listed(client), await counted(client)) == (told_now, 1)
    assert (await rows(client))["Band/Tide"]["broken"] == ["04.mp3"]
    assert (await albums(client))["Tide"]["wrong"] == 1
    asked = client.app[SERVICE_KEY].libraries.wrong(1, unlooked=True)
    assert [f["name"] for f in asked if not f["looked"]] == ["01.mp3", "02.mp3", "03.mp3"]
    # What playing it whole told stays; one that only has another checksum plays.
    assert client.app[SERVICE_KEY].libraries.stale(1, "Band/Tide") == {"01.mp3", "02.mp3", "03.mp3"}
    await unread._renew(client.app)
    assert await listed(client) == {"Band/Tide/02.mp3": short, "Band/Tide/04.mp3": inside["why"]}
    assert client.app[SERVICE_KEY].libraries.stale(1) == set()
    report = (await said(client, "/api/libraries/1/report"))["report"]
    told = {s["section"]: [f.get("file") for f in s["findings"]] for s in report["sections"]}
    assert (told["unreadable"], told["flaws"]) == (["02.mp3", "04.mp3"], ["05.mp3"])
    # Also in a report from before there was a section for them.
    libraries = client.app[SERVICE_KEY].libraries
    old = {**report, "sections": [s for s in report["sections"] if s["section"] != "flaws"]}
    now = library.standing(libraries, 1, old)["sections"]
    assert [s["section"] for s in now] == [s["section"] for s in report["sections"]]
    assert now == report["sections"]
    # Its disk away, what is known stays, to be looked at another time.
    conn.execute("UPDATE files SET read_v = 5 WHERE name = '02.mp3'")
    folder.rename(folder.parent / "Elsewhere")
    await unread._renew(client.app)
    assert client.app[SERVICE_KEY].libraries.stale(1, "Band/Tide") == {"02.mp3"}


@pytest.fixture(autouse=True)
def quiet(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(watch, "TICK", 600.0)


async def test_the_list_leaves_them_to_the_renewal(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    folder = tmp_path / "share" / "old" / "Band" / "Tide"
    folder.mkdir(parents=True)
    (folder / "01.wv").write_bytes(CLOSED)
    client = await service(aiohttp_client, tmp_path, "inplace")
    conn = client.app[SERVICE_KEY].libraries.conn
    conn.execute('UPDATE files SET read_v = 5, wrong = \'{"kind": "short", "why": "Stops early"}\'')
    found = await said(client, "/api/libraries/1/unreadable")
    assert (found["files"], found["well"], found["mended"]) == ([], 0, [])
    assert conn.execute("SELECT read_v FROM files").fetchall() == [(5,)]
    await unread._renew(client.app)
    assert conn.execute("SELECT wrong, played, read_v FROM files").fetchall() == [(None, None, 6)]


@pytest.mark.skipif(shutil.which("flac") is None, reason="needs flac, which the image has")
async def test_flac_files_said_to_be_damaged_are_measured_after_an_update(
    aiohttp_client: ClientMaker, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Those played whole are played whole again, as their beginning tells nothing of it."""
    folder = tmp_path / "share" / "old" / "Band" / "Tide"
    folder.mkdir(parents=True)
    data = bytearray(made.flac(60, block=400))
    data[30] ^= 1  # not silent: silence stands where FLAC's program can't decode
    at = [m.start() for m in re.finditer(rb"\xff\xf8", bytes(data))]
    for name, first, last in (("1.flac", 300, 310), ("2.flac", 300, 400), ("3.flac", 1, 60)):
        hurt = bytes(data[: at[first]]) + bytes(at[last] - at[first]) + bytes(data[at[last] :])
        (folder / name).write_bytes(hurt)
    client = await service(aiohttp_client, tmp_path, "inplace")
    libraries = client.app[SERVICE_KEY].libraries
    conn = libraries.conn
    before = '{"kind": "damaged", "why": "Damaged 0:00 into it: players skip there.", "at": 0}'
    conn.execute("UPDATE files SET wrong = ?", (before,))
    conn.execute("UPDATE files SET played = '2026-12-27T10:00:00+00:00' WHERE name < '3'")
    for statement in SCHEMA[37]:
        conn.execute(statement)
    libraries.touched(1, shape=False)
    assert (await listed(client), await counted(client)) == ({}, 0)
    with caplog.at_level("INFO"):
        await unread._renew(client.app)
    assert "3 files said to be damaged are looked at again" in caplog.text
    assert "of 3 files looked at again 0 are whole, 1 play but are damaged, 2 don’t play" in (
        caplog.text
    )
    assert await listed(client) == {
        "Band/Tide/2.flac": "Damaged 0:15 into it: players skip there, or stop.",
        "Band/Tide/3.flac": "Damaged 0:00 into it: players skip there, or stop.",
    }
    assert await counted(client) == 2
    report = (await said(client, "/api/libraries/1/report"))["report"]
    told = {s["section"]: [f.get("file") for f in s["findings"]] for s in report["sections"]}
    assert (told["unreadable"], told["flaws"]) == (["2.flac", "3.flac"], ["1.flac"])
    played = conn.execute("SELECT name FROM files WHERE played > '2026-12-27T11'").fetchall()
    assert [str(row[0]) for row in played] == ["1.flac", "2.flac"]


def test_lyrics_that_count_as_plain_are_looked_at_again(tmp_path: Path) -> None:
    """Synced lyrics under a title line counted as plain ones (lrc.py): only a file with plain
    ones is read again, and what is known of whether it plays stays."""
    folder = tmp_path / "music" / "A"
    folder.mkdir(parents=True)
    words = {"1.mp3": "plain", "2.mp3": "synced", "3.mp3": ""}
    for name in words:
        (folder / name).write_bytes(made.mp3(20))
    then = "2026-12-20T00:00:00+00:00"
    _rc31(tmp_path / "curator.db", [(name, "", then) for name in words])
    conn = sqlite3.connect(tmp_path / "curator.db", isolation_level=None)
    for name, lyrics in words.items():
        conn.execute(
            "UPDATE files SET extra = json_object('lyrics', ?) WHERE name = ?", (lyrics, name)
        )
    conn.close()
    libraries = Libraries(open_database(tmp_path / "curator.db"))
    assert libraries.stale(1, "A") == {"1.mp3"}
    played = libraries.conn.execute("SELECT DISTINCT played FROM files").fetchall()
    assert played == [(then,)]


@pytest.mark.parametrize("why", ["schema", "lyrics"])
async def test_played_whole_and_read_again_it_is_read_once(
    aiohttp_client: ClientMaker, tmp_path: Path, why: str
) -> None:
    """Files that play from beginning to end and are to be read again, by the schema's step or
    as the lyrics beside one couldn't be opened, stayed so, and were read by every check."""
    folder = tmp_path / "share" / "old" / "Band" / "Tide"
    track(folder / "01.mp3", 1, WHOLE)
    words = folder / "01.lrc"
    words.write_text("[00:01.00] Words")
    if why == "lyrics":
        words.chmod(0)
    client = await service(aiohttp_client, tmp_path, "inplace")
    await posted(client, "/api/libraries/1/health", {"folders": ["Band/Tide"]})
    libraries = client.app[SERVICE_KEY].libraries
    [(played,)] = libraries.conn.execute("SELECT played FROM files").fetchall()
    assert played
    words.chmod(0o644)
    if why == "schema":
        libraries.conn.execute("UPDATE files SET read_v = 5")
    read = []
    for _ in range(2):
        job = (await posted(client, "/api/libraries/1/scan", {}))[1]["job"]["id"]
        read.append([r["subject"] for r in client.app[SERVICE_KEY].jobs.results(job)])
    assert read == [["Band/Tide"], []]
    known = "SELECT played, json_extract(extra, '$.lyrics') FROM files"
    assert libraries.conn.execute(known).fetchall() == [(played, "synced")]
