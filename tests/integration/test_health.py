# SPDX-License-Identifier: GPL-3.0-or-later
"""Whether each file plays (decision 0113): looked at as a library is loaded, played whole by
Library's Health check, listed with why, and known of the file wherever the curator puts it."""

import asyncio
from pathlib import Path
from typing import Any

import pytest
from mediafile import MediaFile
from sounds_for_tests import mp3
from test_unread import Client, ClientMaker, idle, posted, rows, said, service

from gexis_curator import jobs, playing, unread
from gexis_curator.app import JOBS_KEY
from gexis_curator.jobs import SCHEDULER_KEY
from gexis_curator.proposals import MATCH_KEY

RELEASE = "a" * 8 + "-0000-0000-0000-000000000001"


def track(path: Path, n: int, data: bytes, album: str = "Tide", **more: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    media = MediaFile(str(path))
    media.title, media.album, media.artist = f"Song {n}", album, "Band"
    media.albumartist, media.year, media.track = "Band", 2001, n
    media.mb_albumid = more.get("release", RELEASE)
    media.mb_trackid = f"recording-{n}"
    media.disc = more.get("disc")
    media.save()


WHOLE = mp3(60)


def damaged() -> bytes:
    data = bytearray(mp3(80))
    at = len(data) // 2
    data[at : at + 40000] = bytes(range(1, 251)) * 160
    return bytes(data)


def skips() -> bytes:
    """A tenth of a second of it is lost, or a little more."""
    data = bytearray(mp3(80))
    at = len(data) // 4
    data[at : at + 3000] = bytes(range(1, 251)) * 12
    return bytes(data)


def library(root: Path) -> Path:
    """Two albums: in one, a file that breaks off, and one damaged inside."""
    folder = root / "Band" / "Tide"
    track(folder / "01.mp3", 1, WHOLE)
    track(folder / "02.mp3", 2, mp3(70))
    data = (folder / "02.mp3").read_bytes()
    (folder / "02.mp3").write_bytes(data[: len(data) // 2])
    track(folder / "03.mp3", 3, damaged())
    for n in (1, 2):
        track(root / "Band" / "Ebb" / f"0{n}.mp3", n, WHOLE, album="Ebb")
    return folder


async def listed(client: Client, query: str = "", number: int = 1) -> dict[str, str]:
    """What is wrong with each file, as told: those that don't play, and the damaged that do; of a
    health check, or one of them (query)."""
    if query:
        found = await said(client, f"/api/libraries/{number}/unreadable{query}")
        files = [*found["files"], *found["few"]]
        return {f"{f['folder']}/{f['name']}": f["why"] for f in files}
    out = {}
    for row in (await said(client, f"/api/libraries/{number}/damage"))["rows"]:
        at = f"/api/libraries/{number}/damage?folder={row['folder']}"
        for f in (await said(client, at))["files"]:
            out[f"{row['folder']}/{f['name']}"] = f["why"]
    return out


async def albums(client: Client) -> dict[str, dict[str, Any]]:
    found = (await said(client, "/api/libraries/1/albums"))["albums"]
    return {a["title"]: a for a in found}


async def flagged(client: Client) -> dict[str, list[str]]:
    report = (await said(client, "/api/libraries/1/report"))["report"]
    return {
        s["section"]: [f["message"] for f in s["findings"]]
        for s in report["sections"]
        if s["section"] in ("unreadable", "flaws", "ignored") and s["findings"]
    }


async def wrong(client: Client) -> int:
    return int((await said(client, "/api/libraries"))["libraries"][0]["counts"]["wrong"])


async def test_what_doesnt_play_is_known_from_loading_and_from_playing_it_whole(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    folder = library(tmp_path / "share" / "old")
    client = await service(aiohttp_client, tmp_path, "inplace")
    short = "Stops early: 0:35 of 1:10 are there."
    # It plays, so it isn't one of those that don't.
    assert await wrong(client) == 0
    assert await listed(client) == {"Band/Tide/02.mp3": short}
    assert await flagged(client) == {"flaws": [f"02.mp3: {short}"]}
    row = (await rows(client))["Band/Tide"]
    assert (row["unread"], row["broken"]) == ([], [])
    assert row["damage"] == {
        "files": 1,
        "worst": 3,
        "how": None,
        "aside": 0,
    }  # nothing goes from here
    now = await albums(client)
    assert {t: (a["wrong"], a["played"]) for t, a in now.items()} == {
        "Tide": (0, False),
        "Ebb": (0, False),
    }

    both = {"folders": ["Band/Tide", "Band/Ebb"]}
    _, about = await posted(client, "/api/libraries/1/health/about", both)
    assert (about["albums"], about["files"], about["seconds"]) == (2, 5, None)
    assert about["bytes"] == sum(p.stat().st_size for p in folder.parent.rglob("*.mp3"))
    before = {p: p.read_bytes() for p in folder.parent.rglob("*") if p.is_file()}
    status, began = await posted(client, "/api/libraries/1/health", both)
    assert status == 202
    job = client.app[JOBS_KEY].get(began["job"]["id"])
    assert job is not None and job["outcomes"] == {"hurt": 1, "plays": 1}
    assert job["name"] == {"act": "Health check of", "what": "2 albums"}
    assert before == {p: p.read_bytes() for p in folder.parent.rglob("*") if p.is_file()}
    inside = "A dropout of 10.0 s, 0:40 into it."
    both_wrong = {"Band/Tide/02.mp3": short, "Band/Tide/03.mp3": inside}
    assert await listed(client, f"?job={began['job']['id']}") == both_wrong
    now = await albums(client)
    assert {t: (a["wrong"], a["played"]) for t, a in now.items()} == {
        "Tide": (0, True),
        "Ebb": (0, True),
    }

    # The report says so at once, though it was made before the check.
    assert (await flagged(client))["flaws"] == [f"02.mp3: {short}", f"03.mp3: {inside}"]

    # Written and renamed, its music is what it was.
    edit = {"folders": ["Band/Tide"], "album": {"genre": "Folk"}, "now": True}
    assert (await posted(client, "/api/libraries/1/edit", edit))[0] == 202
    rename = {"folders": ["Band/Tide"], "album": {}, "rename": True}
    assert (await posted(client, "/api/libraries/1/edit", rename))[0] == 202
    assert not folder.exists()
    now = await albums(client)
    at = now["Tide"]["folder"]
    assert at != "Band/Tide" and now["Tide"]["played"] is True
    names = {why: name.rsplit("/", 1)[1] for name, why in (await listed(client)).items()}
    assert set(names) == {short, inside} and names[short] != "02.mp3"

    # Left as it is, it isn't told of, stays the album's, and isn't told of by the next check.
    leave = {"folder": at, "name": names[inside], "ignore": True}
    assert (await posted(client, "/api/libraries/1/leave", leave))[0] == 200
    assert await listed(client) == {f"{at}/{names[short]}": short}
    files = (await said(client, f"/api/libraries/1/album?folder={at}"))["files"]
    assert [(f["ignored"], f["wrong"]) for f in files] == [
        (False, None),
        (False, short),
        (False, None),
    ]
    assert await flagged(client) == {
        "flaws": [f"{names[short]}: {short}"],
        "ignored": [f"{names[inside]}: {inside}"],
    }
    await posted(client, "/api/libraries/1/health", {"folders": [at], "now": True})
    assert await listed(client) == {f"{at}/{names[short]}": short}

    # A whole copy in its place, put there by another program.
    track(tmp_path / "share" / "old" / at / names[short], 2, WHOLE)
    await posted(client, "/api/libraries/1/scan", {})
    assert (await listed(client), await wrong(client)) == ({}, 0)
    assert await flagged(client) == {"ignored": [f"{names[inside]}: {inside}"]}
    assert (await albums(client))["Tide"]["played"] is False


async def test_a_damaged_file_that_plays_is_told_in_the_report_alone(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Files that play were listed as ones that don't (rc.32 findings)."""
    folder = tmp_path / "share" / "old" / "Band" / "Tide"
    track(folder / "01.mp3", 1, mp3(100))
    data = (folder / "01.mp3").read_bytes()
    (folder / "01.mp3").write_bytes(data[: len(data) * 97 // 100])
    track(folder / "02.mp3", 2, skips())
    client = await service(aiohttp_client, tmp_path, "inplace")
    little = "Stops a little early: 1:37 of 1:40 are there."

    async def report() -> dict[str, list[str]]:
        found = (await said(client, "/api/libraries/1/report"))["report"]
        return {s["section"]: [f["message"] for f in s["findings"]] for s in found["sections"]}

    now = await report()
    assert (now["unreadable"], now["flaws"]) == ([], [f"01.mp3: {little}"])
    assert (await listed(client), await wrong(client)) == ({"Band/Tide/01.mp3": little}, 0)
    row = (await rows(client))["Band/Tide"]
    assert (row["unread"], row["broken"]) == ([], [])
    assert (await albums(client))["Tide"]["wrong"] == 0
    # A health check says what it came to, and that the album plays.
    _, body = await posted(client, "/api/libraries/1/health", {"folders": ["Band/Tide"]})
    job = client.app[JOBS_KEY].get(body["job"]["id"])
    assert job is not None and job["outcomes"] == {"hurt": 1}
    came = await said(client, f"/api/libraries/1/unreadable?job={job['id']}")
    assert (came["files"], came["small"]) == ([], 2)
    assert [(f["name"], f["why"], f["plays"]) for f in came["few"]] == [
        ("01.mp3", little, True),
        ("02.mp3", "A dropout of 0.8 s, 0:20 into it.", True),
    ]
    # There can be thousands: all are counted, and the first are sent.
    monkeypatch.setattr(unread, "FIRST", 1)
    came = await said(client, f"/api/libraries/1/unreadable?job={job['id']}")
    assert (came["small"], len(came["few"])) == (2, 1)
    assert (len(await listed(client)), await wrong(client)) == (2, 0)
    assert len((await report())["flaws"]) == 2


async def test_a_copy_breaks_off_where_its_original_does(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """What is known of a file is known of its copy in the library, without another look."""
    folder = library(tmp_path / "share" / "old")
    client = await service(aiohttp_client, tmp_path, load="identify")
    short = "Stops early: 0:35 of 1:10 are there."
    assert await listed(client) == {"Band/Tide/02.mp3": short}
    # Its album goes once the user says so (decision 0127).
    for level in (1, 2, 3, 4):
        goes = {"level": level, "how": "copy"}
        assert (await posted(client, "/api/libraries/1/damage/levels", goes))[0] == 200
    assert (await posted(client, "/api/libraries/1/move", {}))[0] == 202
    [(name, why)] = (await listed(client, number=2)).items()
    assert why == short
    copy = tmp_path / "share" / "new" / name
    assert copy.stat().st_size < (folder / "03.mp3").stat().st_size
    looked = client.app[MATCH_KEY].libraries.stale(2)
    assert looked == set()


async def test_quarantine_takes_what_doesnt_play(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    folder = tmp_path / "share" / "old" / "Band" / "Tide"
    for n in (1, 2):
        track(folder / f"0{n}.mp3", n, WHOLE, release=None)
    data = (folder / "01.mp3").read_bytes()
    (folder / "01.mp3").write_bytes(data[: len(data) // 2])
    client = await service(aiohttp_client, tmp_path, "inplace", load="identify")
    was = client.app[MATCH_KEY].proposals.find(1, "Band/Tide")
    assert was is not None and was["state"] == "sure"
    assert [c["file"] for c in was["chosen"]["changes"]] == ["01.mp3"]
    [(name, why)] = (await listed(client)).items()
    files = [{"folder": "Band/Tide", "name": name.rsplit("/", 1)[1], "why": why}]
    status, body = await posted(client, "/api/libraries/1/quarantine", {"files": files})
    assert (status, body["files"]) == (202, 1)
    assert (Path(body["to"]) / "Band" / "Tide" / "01.mp3").is_file()
    assert await listed(client) == {}
    # Identified with it, the album is identified again without it.
    jobs = client.app[JOBS_KEY]
    matches = [j["id"] for j in jobs.all() if j["kind"] == "match"]
    assert len(matches) == 2
    assert [u["subject"] for u in jobs.results(matches[0])] == ["Band/Tide"]
    # Taken out again, it is looked at again by the check that follows.
    assert (await posted(client, f"/api/jobs/{body['job']['id']}/undo", {}))[0] == 202
    assert list(await listed(client)) == ["Band/Tide/01.mp3"]


@pytest.mark.parametrize("body", [{"folders": ["Nowhere"]}, {"folders": [3]}])
async def test_an_album_that_isnt_there(
    aiohttp_client: ClientMaker, tmp_path: Path, body: dict[str, Any]
) -> None:
    library(tmp_path / "share" / "old")
    client = await service(aiohttp_client, tmp_path, "inplace")
    assert (await posted(client, "/api/libraries/1/health", body))[0] == 422
    assert (await posted(client, "/api/libraries/9/health", body))[0] == 404


async def test_an_album_of_disc_folders(aiohttp_client: ClientMaker, tmp_path: Path) -> None:
    home = tmp_path / "share" / "old" / "Band" / "Two Discs"
    for disc in (1, 2):
        track(home / f"CD{disc}" / "01.mp3", 1, WHOLE, disc=disc)
    data = (home / "CD2" / "01.mp3").read_bytes()
    (home / "CD2" / "01.mp3").write_bytes(data[: len(data) // 2])
    client = await service(aiohttp_client, tmp_path, "inplace")
    short = "CD2/01.mp3: Stops early: 0:30 of 1:00 are there."
    assert await flagged(client) == {"flaws": [short]}
    _, body = await posted(client, "/api/libraries/1/health", {"folders": ["Band/Two Discs"]})
    job = client.app[JOBS_KEY].get(body["job"]["id"])
    assert job is not None and job["outcomes"] == {"hurt": 1}
    assert len(await listed(client, f"?job={job['id']}")) == 1
    # Chosen in the report, where it is named from the album's folder.
    asked = "?folder=Band/Two Discs&name=CD2/01.mp3"
    assert len(await listed(client, asked)) == 1
    leave = {"folder": "Band/Two Discs", "name": "CD2/01.mp3", "ignore": True}
    assert (await posted(client, "/api/libraries/1/leave", leave))[0] == 200
    assert await flagged(client) == {"ignored": [short]}
    assert (await posted(client, "/api/libraries/1/leave", {**leave, "ignore": False}))[0] == 200
    assert await flagged(client) == {"flaws": [short]}


async def test_a_track_shorter_than_on_its_release(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """An MP3 that doesn't say how long it is can be cut without a trace: its release tells."""
    folder = tmp_path / "share" / "old" / "Band" / "Tide"
    track(folder / "01.mp3", 1, mp3(60, says=False))
    track(folder / "02.mp3", 2, mp3(100, says=False)[:-200_000])
    client = await service(aiohttp_client, tmp_path, "inplace")
    matches = client.app[MATCH_KEY]
    lengths = {"recording-1": 61.0, "recording-2": 240.0}
    files = [{"file": "0.mp3", "recording": r, "length": n} for r, n in lengths.items()]
    release = {"release": RELEASE, "files": files}
    chosen: dict[str, Any] = {"release": RELEASE, "changes": [], "cover": None}
    matches.proposals.keep(1, "Band/Tide", "applied", [release], chosen, {}, None)
    for _ in range(2):  # read from what identifying found, then as it was kept
        await posted(client, "/api/libraries/1/scan", {})
        report = (await said(client, "/api/libraries/1/report"))["report"]
        [shorter] = [s["findings"] for s in report["sections"] if s["section"] == "shorter"]
        assert [f["file"] for f in shorter] == ["02.mp3"]
        assert shorter[0]["message"].endswith(", 4:00 on its release")
        assert playing.lengths(matches, 1) == {"Band/Tide": lengths}
        matches.proposals.conn.execute("DELETE FROM proposal_parts")


async def test_an_album_renamed_while_it_is_played(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What was heard of files that have other names by then isn't lost: they are played once
    more, where they are now, by the same job."""
    library(tmp_path / "share" / "old")
    client = await service(aiohttp_client, tmp_path, "inplace")
    libraries, first = client.app[MATCH_KEY].libraries, True
    real = libraries.heard

    def renamed(number: int, folder: str, files: Any) -> int:
        nonlocal first
        if first and folder == "Band/Ebb":
            first = False
            rows = [
                {**f, "mtime_ns": 1, "size": 1, "images": 0}
                for f in libraries.album(number, folder)["files"]  # type: ignore[index]
            ]
            (tmp_path / "share" / "old" / folder).rename(tmp_path / "share" / "old" / "Ebb")
            libraries.moved(number, folder, "Ebb", rows, None)
            client.app[JOBS_KEY].follow(number, folder, "Ebb", 0)
        return real(number, folder, files)

    monkeypatch.setattr(libraries, "heard", renamed)
    folders = {"folders": ["Band/Ebb", "Band/Tide"]}
    _, body = await posted(client, "/api/libraries/1/health", folders)
    job = client.app[JOBS_KEY].get(body["job"]["id"])
    assert job is not None and job["outcomes"] == {"hurt": 1, "plays": 1}
    assert {t: a["played"] for t, a in (await albums(client)).items()} == {
        "Tide": True,
        "Ebb": True,
    }


async def test_a_large_folder_is_played_a_piece_at_a_time(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Cancel, a pause or a restart comes between two pieces, and what was played is known."""
    folder = tmp_path / "share" / "old" / "Podcast"
    for n in range(1, 8):
        track(folder / f"{n:02d}.mp3", n, WHOLE if n != 6 else damaged())
    monkeypatch.setattr(playing, "PIECE", 2)
    monkeypatch.setattr(jobs, "KINDS", {**jobs.KINDS, "health": "kinds_for_tests:slow_health"})
    client = await service(aiohttp_client, tmp_path, "inplace")
    pieces, queue = tmp_path / "share" / "pieces", client.app[JOBS_KEY]
    conn = queue.conn

    def played() -> int:
        return int(conn.execute("SELECT COUNT(played) FROM files").fetchone()[0])

    async def begin(pieces_done: int) -> int:
        answer = await client.post("/api/libraries/1/health", json={"folders": ["Podcast"]})
        job = int((await answer.json())["job"]["id"])
        while played() < 2 * pieces_done:
            assert queue.state(job) in ("queued", "running"), queue.results(job)
            await asyncio.sleep(0.02)
        return job

    async def said_to(job: int, action: str) -> None:
        assert (await client.post(f"/api/jobs/{job}/{action}", json={})).status == 200
        while job in client.app[SCHEDULER_KEY].current:
            await asyncio.sleep(0.02)

    cancelled = await begin(1)
    await said_to(cancelled, "cancel")
    done = played()
    assert 2 <= done < 7 and queue.state(cancelled) == "cancelled"
    conn.execute("UPDATE files SET played = NULL")
    pieces.unlink()
    paused = await begin(1)
    await said_to(paused, "pause")
    before = pieces.read_text().split("\n")
    assert queue.results(paused)[0]["state"] == "pending"
    await said_to(paused, "resume")
    await idle(client)
    # It went on where it was, and says what came of the whole folder.
    assert pieces.read_text() == "01 02\n03 04\n05 06\n07\n" and before[0] == "01 02"
    result = queue.results(paused)[0]["result"]
    assert (result["state"], result["hurt"], played()) == ("hurt", 1, 7)
    # In one go, everything is counted.
    conn.execute("UPDATE files SET played = NULL")
    whole = await begin(1)
    await idle(client)
    result = queue.results(whole)[0]["result"]
    size = sum(p.stat().st_size for p in folder.iterdir())
    assert (result["files"], result["bytes"]) == (7, size)


@pytest.mark.parametrize("gone", [(1, 2), (3, 4), (5,), (1, 2, 3, 4, 5)])
async def test_a_piece_of_a_large_folder_gone_from_the_disk_leaves_the_rest(
    aiohttp_client: ClientMaker,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    gone: tuple[int, ...],
) -> None:
    folder = tmp_path / "share" / "old" / "Podcast"
    for n in range(1, 6):
        track(folder / f"{n:02d}.mp3", n, WHOLE)
    monkeypatch.setattr(playing, "PIECE", 2)
    client = await service(aiohttp_client, tmp_path, "inplace")
    for n in gone:
        (folder / f"{n:02d}.mp3").unlink()
    _, body = await posted(client, "/api/libraries/1/health", {"folders": ["Podcast"]})
    queue, left = client.app[JOBS_KEY], [f"{n:02d}.mp3" for n in range(1, 6) if n not in gone]
    names = "SELECT name FROM files WHERE played IS NOT NULL ORDER BY name"
    assert [str(row[0]) for row in queue.conn.execute(names)] == left
    # With none of it there, as while it is being renamed, nothing is said of it.
    came = queue.results(body["job"]["id"])[0]["result"]
    expected = ("plays", len(left)) if left else ("waiting", None)
    assert (came["state"], came.get("files")) == expected
