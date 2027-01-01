# SPDX-License-Identifier: GPL-3.0-or-later
"""An Undo in an album's Changes takes back that album alone, where the job wrote others too, and
an album lists only the jobs that wrote it. Made-up names; the folder is Loose's stand-in."""

import sqlite3
from pathlib import Path
from typing import Any

import pytest
from copies_for_tests import picture
from kinds_for_tests import DISCS
from loose_for_tests import SUMMARY, Away, ClientMaker, begun, brief, held, idle, single, started
from mediafile import Image, ImageType, MediaFile

from gexis_curator.app import JOBS_KEY

ALBUMS = {"A": "Duo/2001 - Whole", "B": "Artist 3/2003 - Album 3", "C": "Artist 4/2004 - Album 4"}
WHOLE = [["release-Whole", ["0.mp3", "1.mp3", "2.mp3"]]]
MODES = pytest.mark.parametrize("mode", ["copy", "move", "inplace"])
ORDERS = pytest.mark.parametrize("order", ["ABC", "CBA", "BAC"])
EDIT = {"folders": [ALBUMS["A"]], "album": {"genre": "Folk"}, "write": True}


async def changes(away: Away, folder: str) -> list[dict[str, Any]]:
    got = await away.client.get(
        f"/api/libraries/{away.home}/album/changes", params={"folder": folder}
    )
    assert got.status == 200
    return list((await got.json())["changes"])


def folders(away: Away) -> list[str]:
    """Every folder of the library, as it is on the disk."""
    return sorted(p.relative_to(away.new).as_posix() for p in away.new.rglob("*") if p.is_dir())


def files(away: Away) -> dict[str, bytes]:
    """Every file of the library, byte for byte."""
    some = (p for p in away.new.rglob("*") if p.is_file())
    return {p.relative_to(away.new).as_posix(): p.read_bytes() for p in some}


def beside(everything: dict[str, bytes], *albums: str) -> dict[str, bytes]:
    """Of these files, those of the albums."""
    return {f: b for f, b in everything.items() if any(f.startswith(f"{a}/") for a in albums)}


async def one(away: Away, folder: str, which: int = -1) -> tuple[int, dict[str, Any]]:
    """Undo, in an album's Changes, of the entry that is listed last (or which); what came."""
    c = (await changes(away, folder))[which]
    body = {"folder": c["folder"], "album": {"library": away.home, "folder": folder}}
    got = await away.client.post(f"/api/jobs/{c['job']}/undo", json=body)
    data = dict(await got.json())
    await idle(away.client)
    return got.status, data


def source(away: Away, mode: str) -> Any:
    """What shows that the folder music comes from is as it was."""
    return away.on_disk() if mode != "inplace" else held(away.new)


async def copied(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str, **what: Any
) -> tuple[Away, Any]:
    away = await begun(aiohttp_client, tmp_path, mode)
    before = source(away, mode)
    await away.went(**(what or {"albums": WHOLE, "singles": single("albums", 3, 4)}))
    return away, before


# ── What an album lists ──────────────────────────────────────────────────────────


@MODES
async def test_an_album_lists_its_own_jobs_only(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str
) -> None:
    """Three albums of one folder, each written by a job of its own: each lists one."""
    away = await begun(aiohttp_client, tmp_path, mode)
    for what in (
        {"albums": WHOLE},
        {"singles": single("albums", 3)},
        {"singles": single("albums", 4)},
    ):
        await away.went(**what)
    for folder in ALBUMS.values():
        assert len(await changes(away, folder)) == 1
    # The folder itself, asked about, still lists its jobs.
    listed = await away.client.get(
        f"/api/libraries/{away.home}/album/changes", params={"folder": "Many"}
    )
    assert listed.status == 200


@MODES
async def test_the_entry_says_what_is_this_albums(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str
) -> None:
    away, _ = await copied(aiohttp_client, tmp_path, mode)
    [a] = await changes(away, ALBUMS["A"])
    [c] = await changes(away, ALBUMS["C"])
    assert (a["here"], c["here"]) == (3, 1)
    assert a["shared"] and c["shared"] and a["from"].endswith("/Many")
    if mode == "copy":
        assert (a["copy"]["files"], c["copy"]["files"]) == (3, 1)


async def test_an_ordinary_album_says_nothing_of_others(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path, "copy")
    await away.went(albums=WHOLE)
    [a] = await changes(away, ALBUMS["A"])
    assert "shared" not in a and a["here"] == 3


# ── One album of a job alone ─────────────────────────────────────────────────────


@MODES
@ORDERS
async def test_each_of_three_albums_alone(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str, order: str
) -> None:
    away, before = await copied(aiohttp_client, tmp_path, mode)
    for n, key in enumerate(order):
        left = order[n + 1 :]
        stand = beside(files(away), *(ALBUMS[k] for k in left))
        status, data = await one(away, ALBUMS[key])
        assert status == 202, data
        assert data["job"]["name"]["what"] == "1 album"
        shelf = await away.shelf()
        assert not any(ALBUMS[k] in shelf for k in order[: n + 1])
        assert all(ALBUMS[k] in shelf for k in left)
        # The others, with their tags, byte for byte.
        assert beside(files(away), *(ALBUMS[k] for k in left)) == stand
        for k in left:
            assert len(await changes(away, ALBUMS[k])) == 1
    assert source(away, mode) == before
    if mode != "inplace":
        assert files(away) == {} and folders(away) == []


@MODES
async def test_the_folder_in_identify_gets_back_that_albums_files_alone(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str
) -> None:
    away, _ = await copied(aiohttp_client, tmp_path, mode)
    assert brief(await away.row()) == {"rows": [], "look": 1, "went": 5}
    await one(away, ALBUMS["C"])
    assert brief(await away.row()) == {"rows": [], "ready": 1, "look": 1, "went": 4}
    await one(away, ALBUMS["A"])
    assert brief(await away.row()) == {
        "rows": [("Whole", "album", 3, 4)],
        "ready": 1,
        "look": 1,
        "went": 1,
    }
    await one(away, ALBUMS["B"])
    assert brief(await away.row()) == SUMMARY


async def test_the_name_of_one_album_undone(aiohttp_client: ClientMaker, tmp_path: Path) -> None:
    away, _ = await copied(aiohttp_client, tmp_path, "copy")
    _, data = await one(away, ALBUMS["C"])
    assert data["job"]["name"] == {"act": "Remove the copy of", "what": "1 album"}
    away, _ = await copied(aiohttp_client, tmp_path / "again", "move")
    _, data = await one(away, ALBUMS["C"])
    assert data["job"]["name"] == {"act": "Put back songs of", "what": "1 album"}


@pytest.mark.parametrize("mode", ["copy", "move"])
async def test_the_whole_job_afterwards_takes_back_what_is_left(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str
) -> None:
    away = await begun(aiohttp_client, tmp_path, mode)
    before = away.on_disk()
    job = await away.went(albums=WHOLE, singles=single("albums", 3, 4))
    assert (await one(away, ALBUMS["B"]))[0] == 202
    stand = beside(files(away), ALBUMS["A"], ALBUMS["C"])
    assert len(stand) == 4
    # From Jobs: the job's own Undo, and its name says its albums, not its folders.
    answer = await away.client.post(f"/api/jobs/{job}/undo", json={})
    data = await answer.json()
    assert answer.status == 202 and data["job"]["name"]["what"] == "2 albums"
    await idle(away.client)
    assert files(away) == {} and away.on_disk() == before
    assert not await away.shelf()


async def test_the_whole_job_named_by_its_albums(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path, "copy")
    job = await away.went(albums=WHOLE, singles=single("albums", 3, 4))
    answer = await away.client.post(f"/api/jobs/{job}/undo", json={})
    assert (await answer.json())["job"]["name"] == {
        "act": "Remove the copies of",
        "what": "3 albums",
    }
    await idle(away.client)


@pytest.mark.parametrize("mode", ["copy", "move"])
async def test_an_album_filled_by_two_jobs(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str
) -> None:
    away = await begun(aiohttp_client, tmp_path, mode)
    before = away.on_disk()
    for n in range(3):
        await away.went(albums=[["release-Whole", [f"{n}.mp3"]]])
    got = await changes(away, ALBUMS["A"])
    assert [c["here"] for c in got] == [1, 1, 1]
    stand = files(away)
    # The middle one: that file alone.
    assert (await one(away, ALBUMS["A"], 1))[0] == 202
    now = files(away)
    assert len(now) == 2 and all(now[f] == stand[f] for f in now)
    assert len(await changes(away, ALBUMS["A"])) == 2
    for _ in range(2):
        assert (await one(away, ALBUMS["A"]))[0] == 202
    assert files(away) == {} and away.on_disk() == before


async def test_two_albums_under_one_artists_folder(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("KINDS_SONG_4_BY", "Artist 3")
    away, before = await copied(aiohttp_client, tmp_path, "copy")
    one_of, two_of = "Artist 3/2003 - Album 3", "Artist 3/2004 - Album 4"
    assert {"Artist 3", one_of, two_of} <= set(folders(away))
    assert (await one(away, one_of))[0] == 202
    # Its folder stays while the other album is in it, and is its to take away.
    assert {"Artist 3", two_of} <= set(folders(away)) and one_of not in folders(away)
    assert (await one(away, two_of))[0] == 202
    assert "Artist 3" not in folders(away)
    assert (await one(away, ALBUMS["A"]))[0] == 202
    assert folders(away) == [] and away.on_disk() == before


async def test_the_artists_folder_stays_with_the_last_album_taken_in_the_other_order(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("KINDS_SONG_4_BY", "Artist 3")
    away, before = await copied(aiohttp_client, tmp_path, "move")
    for folder in ("Artist 3/2004 - Album 4", "Artist 3/2003 - Album 3", ALBUMS["A"]):
        assert (await one(away, folder))[0] == 202
    assert folders(away) == [] and away.on_disk() == before


@MODES
async def test_disc_folders(aiohttp_client: ClientMaker, tmp_path: Path, mode: str) -> None:
    """The album's files lie in two disc folders of the folder they come from."""
    at = "music" if mode == "inplace" else "music/old"
    away = Away(await started(aiohttp_client, tmp_path, mode, at, "Discs"), tmp_path, "Discs")
    if mode == "inplace":
        away.home, away.source, away.new = 1, 1, tmp_path / "music"
        await away.client.post("/api/libraries/1/match", json={"folders": ["Discs"]})
        await idle(away.client)
    else:
        await away.identified()
    before = source(away, mode)
    ways = {DISCS[n]: {"way": "albums", "album": f"Album {n}"} for n in (3, 4)}
    await away.went(albums=[["release-Whole", [DISCS[0], DISCS[1], DISCS[2]]]], singles=ways)
    stand = beside(files(away), ALBUMS["A"], ALBUMS["B"])
    status, data = await one(away, ALBUMS["C"])
    assert status == 202, data
    assert beside(files(away), ALBUMS["A"], ALBUMS["B"]) == stand
    for key in "BA":
        assert (await one(away, ALBUMS[key]))[0] == 202
    assert source(away, mode) == before
    if mode != "inplace":
        assert folders(away) == []


@pytest.mark.parametrize("mode", ["copy", "move"])
async def test_an_embedded_cover_written_out_goes_with_its_album(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str
) -> None:
    away = await begun(aiohttp_client, tmp_path, mode)
    for n in range(5):
        media = MediaFile(str(away.old / "Many" / f"{n}.mp3"))
        media.images = [Image(picture(300 + n, "teal"), type=ImageType.front)]
        media.save()
    before = away.on_disk()
    await away.client.post(f"/api/libraries/{away.source}/match", json={"folders": ["Many"]})
    await idle(away.client)
    await away.went(albums=WHOLE, singles=single("albums", 3, 4))
    covers = {f for f in files(away) if f.endswith("cover.jpg")}
    assert len(covers) == 3
    stand = beside(files(away), ALBUMS["A"], ALBUMS["B"])
    assert (await one(away, ALBUMS["C"]))[0] == 202
    now = files(away)
    assert now == stand and not any(f.startswith(ALBUMS["C"]) for f in now)
    assert sum(f.endswith("cover.jpg") for f in now) == 2
    for key in "AB":
        assert (await one(away, ALBUMS[key]))[0] == 202
    assert files(away) == {} and away.on_disk() == before


# ── What came since, and what stopped ────────────────────────────────────────────


@pytest.mark.parametrize("mode", ["copy", "move"])
async def test_a_later_edit_of_one_album_doesnt_block_the_others(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str
) -> None:
    away, before = await copied(aiohttp_client, tmp_path, mode)
    edited = await away.client.post(f"/api/libraries/{away.home}/edit", json=EDIT)
    assert edited.status == 202
    await idle(away.client)
    stand = beside(files(away), ALBUMS["A"])
    status, data = await one(away, ALBUMS["A"], -1)
    # The entry listed last is the copy, and what was written since stands in its way, named
    # as its Changes name it.
    assert status == 409 and "edits" in data["message"] and "Changes" in data["message"]
    assert beside(files(away), ALBUMS["A"]) == stand
    assert (await one(away, ALBUMS["C"]))[0] == 202
    assert (await one(away, ALBUMS["B"]))[0] == 202
    edit = (await changes(away, ALBUMS["A"]))[0]
    assert edit["what"] == "edit"
    undone = await away.client.post(
        f"/api/jobs/{edit['job']}/undo", json={"folder": edit["folder"]}
    )
    assert undone.status == 202
    await idle(away.client)
    assert (await one(away, ALBUMS["A"]))[0] == 202
    assert files(away) == {} and away.on_disk() == before


async def test_a_stop_half_way_is_taken_up_for_the_same_album(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """The folder can't be written to as the copy is taken away: the job is the same job when it
    is taken up again, and does the same album, none of the others'."""
    away, before = await copied(aiohttp_client, tmp_path, "copy")
    stand = beside(files(away), ALBUMS["A"], ALBUMS["B"])
    folder = away.new / ALBUMS["C"]
    folder.chmod(0o555)
    try:
        status, data = await one(away, ALBUMS["C"])
    finally:
        folder.chmod(0o755)
    job = data["job"]["id"]
    assert status == 202 and any(f.startswith(ALBUMS["C"]) for f in files(away))
    assert data["job"]["params"]["album"]["folder"] == ALBUMS["C"]
    # As if the service had gone before it was told of the end.
    conn = away.client.app[JOBS_KEY].conn
    assert isinstance(conn, sqlite3.Connection)
    conn.execute("UPDATE units SET state = 'pending', result = NULL WHERE job_id = ?", (job,))
    conn.execute("UPDATE jobs SET state = 'paused' WHERE id = ?", (job,))
    await away.client.post(f"/api/jobs/{job}/resume", json={})
    await idle(away.client)
    assert beside(files(away), ALBUMS["A"], ALBUMS["B"]) == stand
    assert set(files(away)) == set(stand) and away.on_disk() == before
    assert len(await changes(away, ALBUMS["A"])) == 1 and len(await changes(away, ALBUMS["B"])) == 1
    assert await changes(away, ALBUMS["C"]) == []


async def test_a_file_that_wont_go_stays_offered_and_the_others_are_not_touched(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away, before = await copied(aiohttp_client, tmp_path, "copy")
    stand = beside(files(away), ALBUMS["A"], ALBUMS["B"])
    folder = away.new / ALBUMS["C"]
    folder.chmod(0o555)
    try:
        await one(away, ALBUMS["C"])
        [entry] = await changes(away, ALBUMS["C"])
        assert entry["tried"]["why"]
    finally:
        folder.chmod(0o755)
    assert (await one(away, ALBUMS["C"]))[0] == 202
    assert beside(files(away), ALBUMS["A"], ALBUMS["B"]) == stand
    assert set(files(away)) == set(stand) and away.on_disk() == before


async def test_an_album_not_in_the_job_is_refused(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away = await begun(aiohttp_client, tmp_path, "copy")
    job = await away.went(albums=WHOLE)
    body = {"folder": "Many", "album": {"library": away.home, "folder": ALBUMS["C"]}}
    got = await away.client.post(f"/api/jobs/{job}/undo", json=body)
    assert got.status == 409
    bad = await away.client.post(f"/api/jobs/{job}/undo", json={"album": {"library": 1}})
    assert bad.status == 422
    assert len(files(away)) == 3


# ── An ordinary album is as it was ───────────────────────────────────────────────


@pytest.mark.parametrize("asked", ["whole", "as an album"])
async def test_an_ordinary_album_is_taken_back_whole(
    aiohttp_client: ClientMaker, tmp_path: Path, asked: str
) -> None:
    """A job that wrote one album: its Undo, by the job or by the album, is the one of today."""
    away = await begun(aiohttp_client, tmp_path, "copy")
    before = away.on_disk()
    job = await away.went(albums=WHOLE)
    [entry] = await changes(away, ALBUMS["A"])
    assert "shared" not in entry and entry["here"] == 3
    body: dict[str, Any] = {}
    if asked == "as an album":
        body = {"folder": entry["folder"], "album": {"library": away.home, "folder": ALBUMS["A"]}}
    got = await away.client.post(f"/api/jobs/{job}/undo", json=body)
    data = await got.json()
    assert got.status == 202
    assert data["job"]["name"]["what"] == "1 album"
    await idle(away.client)
    assert files(away) == {} and away.on_disk() == before
    assert await changes(away, ALBUMS["A"]) == []


def test_what_a_folder_says_came_of_an_album_goes_with_its_undo() -> None:
    from gexis_curator.apply import _came_without

    said = {
        "7": [
            {"key": "a", "asked": 3, "went": 3},
            {"key": "b", "asked": 4, "went": 2},
            {"key": "loose", "asked": 3, "went": 3},
        ],
        "8": [{"key": "c", "asked": 1, "went": 1}],
    }
    asked = [
        {"key": "a", "files": ["1", "2", "3"]},
        {"key": "b", "files": ["4", "5", "6", "7"]},
        {"key": "loose", "files": ["8", "9", "10"]},
    ]
    # The whole of a job's: its groups go, also what didn't go of them.
    assert _came_without(said, 7, None, asked) == ({"8": said["8"]}, {"a", "b", "loose"})
    # One album of it: the others' stay as they are.
    left, again = _came_without(said, 7, {"1", "2", "3"}, asked)
    assert (left, again) == ({"7": said["7"][1:], "8": said["8"]}, {"a"})
    # The two of an album that went are all there is to take back of it.
    assert _came_without(said, 7, {"4", "5"}, asked)[1] == {"b"}
    # One of the single songs: the others still went.
    left, again = _came_without(said, 7, {"8"}, asked)
    assert (left["7"][2], again) == ({"key": "loose", "asked": 2, "went": 2}, set())
    assert _came_without(None, 7, None, asked) == ({}, set())


@MODES
async def test_the_last_album_left_of_a_job_is_undone_as_the_screen_asks_for_it(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str
) -> None:
    """The entry says it came out of a mixed folder, so the screen names the album also when no
    other is left of the job; its old folder was written to since by the others' Undo."""
    away, before = await copied(aiohttp_client, tmp_path, mode)
    for key in "AB":
        assert (await one(away, ALBUMS[key]))[0] == 202
    [last] = await changes(away, ALBUMS["C"])
    assert last.get("sorted") is True
    body: dict[str, Any] = {"folder": last["folder"]}
    if last.get("shared") or last.get("sorted"):
        body["album"] = {"library": away.home, "folder": ALBUMS["C"]}
    got = await away.client.post(f"/api/jobs/{last['job']}/undo", json=body)
    assert got.status == 202, await got.json()
    await idle(away.client)
    assert source(away, mode) == before
    if mode != "inplace":
        assert files(away) == {} and folders(away) == []


async def test_what_the_rest_of_a_job_went_to_is_kept_when_its_first_album_is_undone(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """The folder keeps a place the job's other albums went to, so it is done with as before."""
    from gexis_curator.proposals import MATCH_KEY

    away, _ = await copied(aiohttp_client, tmp_path, "copy")
    store = away.client.app[MATCH_KEY].proposals

    def went_to() -> dict[str, str]:
        found = store.find(away.source, away.folder)
        return dict((found["detail"].get("went_to") or {}) if found else {})

    [(job, first)] = went_to().items()
    key = next(k for k, folder in ALBUMS.items() if first.rstrip("/").endswith(folder))
    assert (await one(away, ALBUMS[key]))[0] == 202
    kept = went_to()
    assert kept and kept[job] != first
    assert any(kept[job].endswith(folder) for k, folder in ALBUMS.items() if k != key)


async def test_two_presses_of_one_undo_make_one_job(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """The second press, asked at once or while the job waits, gets the job the first made."""
    import asyncio

    away, _ = await copied(aiohttp_client, tmp_path, "copy")
    [c] = await changes(away, ALBUMS["C"])
    body = {"folder": c["folder"], "album": {"library": away.home, "folder": ALBUMS["C"]}}
    path = f"/api/jobs/{c['job']}/undo"
    first, second = await asyncio.gather(
        away.client.post(path, json=body), away.client.post(path, json=body)
    )
    answers = [await first.json(), await second.json()]
    assert {first.status, second.status} == {202}
    assert answers[0]["job"]["id"] == answers[1]["job"]["id"]
    await idle(away.client)
    undos = [j for j in away.client.app[JOBS_KEY].all() if j["kind"] == "undo"]
    assert len(undos) == 1


# ── The curator's own files of an artist go with the artist's last album ─────────


def with_artist_files(away: Away, folder: str = "Artist 3") -> dict[str, bytes]:
    """The artist's picture and biography as the curator writes them into the folder of an
    artist the library has: on disk, and in what the curator keeps of the artist."""
    import hashlib

    from gexis_curator.artists import ARTISTS_KEY

    made = {"artist.jpg": b"a picture of the artist", "artist.nfo": b"<artist/>"}
    written = []
    for name, data in made.items():
        (away.new / folder / name).write_bytes(data)
        written.append({"name": name, "sha256": hashlib.sha256(data).hexdigest()})
    detail = {"name": folder, "written": written, "written_in": folder}
    away.client.app[ARTISTS_KEY].artists.keep(away.home, "m-" + folder, "written", detail)
    return made


@pytest.mark.parametrize("mode", ["copy", "move"])
async def test_the_curators_files_of_an_artist_go_with_its_only_album(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str
) -> None:
    away, before = await copied(aiohttp_client, tmp_path, mode)
    made = with_artist_files(away)
    assert (await one(away, ALBUMS["B"]))[0] == 202
    # Nothing of the artist is left there: the folder is gone, as it was not there before.
    assert "Artist 3" not in folders(away)
    assert not any(f.startswith("Artist 3/") for f in files(away))
    assert away.on_disk() == before or mode == "move"
    assert made and "Artist 4" in folders(away)


@pytest.mark.parametrize("mode", ["copy", "move"])
async def test_the_curators_files_in_an_album_by_two_artists_go_with_it(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str
) -> None:
    """The picture and biography of the artist shown with such an album are in its own folder,
    which stayed behind with nothing else in it."""
    import hashlib

    from gexis_curator.artists import ARTISTS_KEY

    away, _ = await copied(aiohttp_client, tmp_path, mode)
    artists = away.client.app[ARTISTS_KEY].artists
    made = {"artist.jpg": b"a picture of the artist", "artist.nfo": b"<artist/>"}
    written = []
    for name, data in made.items():
        (away.new / ALBUMS["B"] / name).write_bytes(data)
        sha = hashlib.sha256(data).hexdigest()
        written.append({"name": name, "sha256": sha, "folder": ALBUMS["B"], "mbid": "m-3"})
    artists.wrote(away.home, "release-two", written)
    assert (await one(away, ALBUMS["B"]))[0] == 202
    assert "Artist 3" not in folders(away)
    assert not any(f.startswith("Artist 3/") for f in files(away))


async def test_an_artists_folder_with_a_file_of_the_users_stays_whole(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away, _ = await copied(aiohttp_client, tmp_path, "copy")
    made = with_artist_files(away)
    (away.new / "Artist 3" / "notes.txt").write_bytes(b"mine")
    assert (await one(away, ALBUMS["B"]))[0] == 202
    # The album goes; nothing that isn't the curator's is touched, so nothing of the artist goes.
    assert {f for f in files(away) if f.startswith("Artist 3/")} == {
        "Artist 3/notes.txt",
        *(f"Artist 3/{n}" for n in made),
    }


async def test_a_picture_the_user_changed_stays_with_its_folder(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    away, _ = await copied(aiohttp_client, tmp_path, "copy")
    with_artist_files(away)
    (away.new / "Artist 3" / "artist.jpg").write_bytes(b"a picture of my own")
    assert (await one(away, ALBUMS["B"]))[0] == 202
    assert files(away)["Artist 3/artist.jpg"] == b"a picture of my own"
    assert (away.new / "Artist 3" / "artist.nfo").exists()


async def test_the_picture_taken_away_is_kept_in_the_curator(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    import hashlib

    from gexis_curator.artists import ARTISTS_KEY

    away, _ = await copied(aiohttp_client, tmp_path, "copy")
    made = with_artist_files(away)
    assert (await one(away, ALBUMS["B"]))[0] == 202
    kept = (
        away.client.app[ARTISTS_KEY].staging
        / f"{hashlib.sha256(made['artist.jpg']).hexdigest()}.jpg"
    )
    assert kept.read_bytes() == made["artist.jpg"]


async def test_one_album_undone_is_called_by_that_album_in_jobs(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """Its progress says "Now: Whole", not the folder the songs came out of."""
    from gexis_curator.jobs import SCHEDULER_KEY

    away, _ = await copied(aiohttp_client, tmp_path, "copy")
    describe = away.client.app[SCHEDULER_KEY].describe
    [entry] = await changes(away, ALBUMS["A"])
    album = {"library": away.home, "folder": ALBUMS["A"]}
    job = {"kind": "undo", "library": f"{away.home}:you", "params": {"album": album}}
    assert describe(job, [entry["folder"]]) == ["Whole"]
    # Once it is gone from the library, by its folder's name without the year.
    assert (await one(away, ALBUMS["A"]))[0] == 202
    assert describe(job, [entry["folder"]]) == ["Whole"]


async def test_a_mixed_folders_own_changes_say_what_its_undo_takes(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """Asked for by the API alone: not an album's entry, but all that is left of the write, which
    its Undo takes back whole."""
    away, before = await copied(aiohttp_client, tmp_path, "copy")
    [mixed] = await changes_of(away, away.source, "Many")
    assert "shared" not in mixed and "sorted" not in mixed
    assert (mixed["here"], mixed["copy"]["files"]) == (5, 5)
    assert (await one(away, ALBUMS["A"]))[0] == 202
    [mixed] = await changes_of(away, away.source, "Many")
    assert (mixed["here"], mixed["copy"]["files"]) == (2, 2)
    body = {"folder": mixed["folder"]}
    got = await away.client.post(f"/api/jobs/{mixed['job']}/undo", json=body)
    assert got.status == 202
    await idle(away.client)
    assert files(away) == {} and away.on_disk() == before
    assert await changes_of(away, away.source, "Many") == []


async def changes_of(away: Away, library: int, folder: str) -> list[dict[str, Any]]:
    got = await away.client.get(
        f"/api/libraries/{library}/album/changes", params={"folder": folder}
    )
    assert got.status == 200
    return list((await got.json())["changes"])
