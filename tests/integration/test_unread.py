# SPDX-License-Identifier: GPL-3.0-or-later
"""Files that can't be read: what is wrong with each, and quarantine for them (decision 0105);
albums that couldn't go into the library say so and why, apart from the sure ones; and what
went with those that did (0104). With the real workers, on made-up music."""

import asyncio
import shutil
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient
from mediafile import MediaFile

from gexis_curator import jobs
from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.config import Config
from gexis_curator.proposals import MATCH_KEY

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
SILENCE = Path(__file__).parents[1] / "fixtures" / "free" / "silence"


async def never_breached(_password: str) -> bool:
    return False


def album(folder: Path, title: str, release: str | None, tracks: int = 2) -> None:
    folder.mkdir(parents=True)
    for n in range(1, tracks + 1):
        path = folder / f"{n:02d} Song {n}.mp3"
        shutil.copyfile(SILENCE / "silence.mp3", path)
        media = MediaFile(str(path))
        media.title, media.album, media.artist = f"Song {n}", title, "Band"
        media.albumartist, media.year, media.track = "Band", 2001, n
        media.mb_albumid = release
        media.save()


BROKEN = {
    "03 zeros.mp3": (bytes(9000), "It holds only zeros"),
    "04 empty.mp3": (b"", "It is empty"),
    "05 page.mp3": (b"<html>Not found</html>" * 9, "It is a web page"),
    "06 picture.mp3": (b"\xff\xd8\xff\xe0" + bytes(range(256)) * 30, "It is a picture, not music"),
    "07 cut.flac": (b"fLaC\x00\x00\x00\x22" + bytes(20), "It ends at once: 28 bytes"),
    "08 noise.mp3": (bytes(range(256)) * 40, "Nothing in it is music the curator knows"),
}


# What stands in for a match.
MATCH = "kinds_for_tests:fake_match"


async def service(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str = "copy", **more: Any
) -> Client:
    (tmp_path / "config").mkdir()
    (tmp_path / "share" / "new").mkdir(exist_ok=True)
    config = Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=(tmp_path / "share",))
    kinds = {**jobs.KINDS, "match": MATCH}
    client = await aiohttp_client(
        create_app(config, cost=Scrypt(n=2**10), breach_check=never_breached, kinds=kinds)
    )
    password = "a fairly long test passphrase"
    await client.post("/api/setup", json={"password": password, "again": password})
    body = {
        "folder": str(tmp_path / "share" / "old"),
        "mode": mode,
        "copy_to": str(tmp_path / "share" / "new") if mode != "inplace" else None,
        "players": ["lyrion"],
        "name": "Music",
        "load": "load",
        **more,
    }
    response = await client.post("/api/libraries", json=body)
    assert response.status == 201, await response.text()
    await idle(client)
    return client


async def idle(client: Client) -> None:
    for _ in range(1200):
        if not client.app[JOBS_KEY].runnable():
            return
        await asyncio.sleep(0.05)
    raise TimeoutError


async def said(client: Client, path: str) -> dict[str, Any]:
    response = await client.get(path)
    assert response.status == 200, await response.text()
    out: dict[str, Any] = await response.json()
    return out


async def posted(client: Client, path: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    response = await client.post(path, json=body)
    out = await response.json()
    await idle(client)
    return response.status, out


async def rows(client: Client) -> dict[str, dict[str, Any]]:
    found = (await said(client, "/api/libraries/1/matches"))["rows"]
    return {r["folder"]: r for r in found}


def broken(root: Path) -> None:
    album(root / "Band" / "Tide", "Tide", "rel-1")
    for name, (data, _why) in BROKEN.items():
        (root / "Band" / "Tide" / name).write_bytes(data)


@pytest.mark.parametrize("mode", ["copy", "inplace"])
async def test_each_says_what_is_wrong_and_goes_into_quarantine(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str
) -> None:
    old = tmp_path / "share" / "old"
    broken(old)
    client = await service(aiohttp_client, tmp_path, mode)
    found = await said(client, "/api/libraries/1/unreadable")
    whys = {f["name"]: f["why"] for f in found["files"]}
    for name, (_data, why) in BROKEN.items():
        assert whys[name].startswith(why), whys[name]
    assert found["how"] == ("copy" if mode == "copy" else "move")
    # Beside the libraries, where no player looks.
    to = tmp_path / "share" / "Quarantine"
    assert found["to"] == str(to) and not to.exists()
    before = {p.name: p.read_bytes() for p in (old / "Band" / "Tide").iterdir()}
    body = {"files": found["files"]}
    status, out = await posted(client, "/api/libraries/1/quarantine", body)
    assert (status, out["files"], out["to"]) == (202, 6, str(to))
    assert out["job"]["name"] == {"act": "Put files in quarantine from", "what": "1 folder"}
    there = {p.name: p.read_bytes() for p in (to / "Band" / "Tide").iterdir()}
    assert there == {n: d for n, d in before.items() if n in whys}
    listed = (to / "What is wrong with these files.txt").read_text()
    assert "Band/Tide/03 zeros.mp3: It holds only zeros" in listed
    left = {p.name for p in (old / "Band" / "Tide").iterdir()}
    assert left == (set(before) if mode == "copy" else {"01 Song 1.mp3", "02 Song 2.mp3"})
    # No longer listed; and again once it is undone.
    assert (await said(client, "/api/libraries/1/unreadable"))["files"] == []
    assert (await rows(client))["Band/Tide"]["unread"] == []
    changes = await said(client, "/api/libraries/1/album/changes?folder=Band/Tide")
    assert [c["what"] for c in changes["changes"]] == ["aside"]
    assert (await posted(client, f"/api/jobs/{out['job']['id']}/undo", {}))[0] == 202
    assert {p.name: p.read_bytes() for p in (old / "Band" / "Tide").iterdir()} == before
    assert not (to / "Band").exists()
    # Nothing is left of what was said of them.
    assert not (to / "What is wrong with these files.txt").exists()
    assert len((await said(client, "/api/libraries/1/unreadable"))["files"]) == 6


async def test_where_quarantine_may_be(aiohttp_client: ClientMaker, tmp_path: Path) -> None:
    old = tmp_path / "share" / "old"
    broken(old)
    client = await service(aiohttp_client, tmp_path)
    files = [{"folder": "Band/Tide", "name": "04 empty.mp3", "why": "It is empty."}]
    for to, status, error in (
        (tmp_path / "share" / "new", 422, "library"),
        (old / "Band", 422, "library"),
        (tmp_path, 422, "folder"),
    ):
        body = {"files": files, "to": str(to)}
        code, out = await posted(client, "/api/libraries/1/quarantine", body)
        assert (code, out["error"]) == (status, error), to
    fine = {"files": [{"folder": "Band/Tide", "name": "01 Song 1.mp3"}]}
    code, out = await posted(client, "/api/libraries/1/quarantine", fine)
    assert (code, out["error"]) == (409, "nothing")
    # The folder chosen is kept for the next time.
    mine = tmp_path / "share" / "to look at"
    mine.mkdir()
    body = {"files": files, "to": str(mine)}
    assert (await posted(client, "/api/libraries/1/quarantine", body))[0] == 202
    assert (mine / "Band" / "Tide" / "04 empty.mp3").exists()
    found = await said(client, "/api/libraries/1/unreadable")
    assert found["to"] == str(mine) and len(found["files"]) == 5
    one = await said(client, "/api/libraries/1/unreadable?folder=Band/Tide&name=05 page.mp3")
    assert [f["name"] for f in one["files"]] == ["05 page.mp3"]


async def test_a_file_the_disk_failed_for_is_read_again(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """A failure of the disk may pass, but a file no one changed was never read again."""
    album(tmp_path / "share" / "old" / "Band" / "Tide", "Tide", "rel-1")
    client = await service(aiohttp_client, tmp_path)
    conn = client.app[MATCH_KEY].libraries.conn
    error = "UnreadableFileError: [Errno 5] Input/output error"
    conn.execute("UPDATE files SET error = ? WHERE name = '01 Song 1.mp3'", (error,))
    assert len(client.app[MATCH_KEY].libraries.wrong(1)) == 1
    await posted(client, "/api/libraries/1/scan", {})
    assert client.app[MATCH_KEY].libraries.wrong(1) == []
    # Or as the list of them opens.
    conn.execute("UPDATE files SET error = ? WHERE name = '02 Song 2.mp3'", (error,))
    found = await said(client, "/api/libraries/1/unreadable")
    assert (found["files"], found["well"]) == ([], 1)
    assert client.app[MATCH_KEY].libraries.wrong(1) == []


async def test_an_album_that_couldn_t_be_copied_is_not_sure_again(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """George's findings of 25 December 2026: each came back among the sure ones, and was
    asked for again, to fail again."""
    old, new = tmp_path / "share" / "old", tmp_path / "share" / "new"
    (old / "Mixed").mkdir(parents=True)
    for name in ("01.mp3", "02.mp3"):
        shutil.copyfile(SILENCE / "silence.mp3", old / "Mixed" / name)
    album(old / "Band" / "Tide", "Tide", "rel-1")
    album(old / "Band" / "Tide (2)", "Tide", "rel-1")
    client = await service(aiohttp_client, tmp_path, load="identify")
    [source] = (await said(client, "/api/libraries/2/sources"))["sources"]
    assert (source["sure"], source["ready"], source["stuck"]) == (1, 2, 0)
    (new / "A").mkdir()
    (new / "A" / "01.mp3").write_text("in the way")
    found = client.app[MATCH_KEY].proposals.find(1, "Mixed")
    assert found is not None
    use = {"proposals": [found["id"]]}
    assert (await posted(client, "/api/libraries/1/use", use))[0] == 202
    row = (await rows(client))["Mixed"]
    assert row["state"] == "sure" and row["stuck"]["code"] == "there"
    [source] = (await said(client, "/api/libraries/2/sources"))["sources"]
    assert (source["sure"], source["stuck"]) == (0, 1)
    # One of two copies of an album goes; the other says which folder has it.
    assert (await posted(client, "/api/libraries/1/move", {}))[0] == 202
    [stuck] = [r for f, r in (await rows(client)).items() if f.startswith("Band") and r["stuck"]]
    assert stuck["stuck"]["at"] == "Band/2001 - Tide"
    assert "already in the library" in stuck["stuck"]["why"]
    # Left where it is, it is no longer to do; and it is again when that is taken back.
    hint = {"folder": stuck["folder"], "hint": "stay", "on": True}
    assert (await posted(client, "/api/libraries/1/hints", hint))[0] == 200
    assert (await rows(client))[stuck["folder"]]["stays"]
    [source] = (await said(client, "/api/libraries/2/sources"))["sources"]
    assert source["stuck"] == 1
    assert (await posted(client, "/api/libraries/1/hints", {**hint, "on": False}))[0] == 200
    [source] = (await said(client, "/api/libraries/2/sources"))["sources"]
    assert source["stuck"] == 2
    # What was in the way gone, it goes when asked for again.
    shutil.rmtree(new / "A")
    assert (await posted(client, "/api/libraries/1/use", use))[0] == 202
    assert (await rows(client))["Mixed"]["copied"] == "A"


async def test_what_went_with_the_albums_is_added_up(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    old = tmp_path / "share" / "old"
    for title in ("Tide", "Reeds"):
        album(old / "Band" / title, title, f"rel-{title}")
        (old / "Band" / title / "cover.jpg").write_bytes(b"a cover")
        (old / "Band" / title / "booklet.pdf").write_bytes(b"a booklet")
        (old / "Band" / title / "01 Song 1.lrc").write_text("[00:01.00] A line")
    (old / "Band" / "artist.jpg").write_bytes(b"a picture")
    album(old / "Rock" / "Alone", "Alone", "rel-3")
    (old / "Rock" / "folder.jpg").write_bytes(b"of a genre, not an artist")
    client = await service(aiohttp_client, tmp_path)
    assert (await posted(client, "/api/libraries/1/move", {}))[0] == 202
    job = next(j["id"] for j in client.app[JOBS_KEY].all() if j["kind"] == "apply")
    report = await said(client, f"/api/jobs/{job}/units")
    want = {"albums": 3, "tracks": 6, "covers": 2, "scans": 2, "lyrics": 2, "artist": 1}
    assert {k: report["carried"][k] for k in want} == want
    assert report["carried"]["bytes"] > 0 and report["whys"] == []
    assert (await said(client, "/api/libraries/1/left"))["carried"]["covers"] == 2
    new = tmp_path / "share" / "new" / "Band"
    assert (new / "artist.jpg").read_bytes() == b"a picture"
    assert not (new / "folder.jpg").exists()
    # The track shows the words of the file beside it (rc.28 findings).
    path = "/api/libraries/2/album/tags?folder=Band/2001 - Tide"
    first = next(f for f in (await said(client, path))["files"] if f["name"].startswith("01"))
    assert first["lyrics"] == "synced"
    assert first["words"] == {"text": "[00:01.00] A line", "from": "01 Song 1.lrc"}


async def test_many_albums_on_their_way_hold_nothing_else_up(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """Working out where 2,079 albums go waited two hours for the 1,128 before them."""
    old = tmp_path / "share" / "old"
    for n in range(jobs.MANY):
        album(old / "Band" / f"Album {n}", f"Album {n}", f"rel-{n}", 1)
    client = await service(aiohttp_client, tmp_path)
    assert (await posted(client, "/api/libraries/1/move", {}))[0] == 202
    queues = {j["kind"]: j["library"] for j in client.app[JOBS_KEY].all() if j["id"] > 2}
    assert (queues["edit"], queues["apply"]) == ("1:you", "1:copy")
    [source] = (await said(client, "/api/libraries/2/sources"))["sources"]
    assert (source["copied"], source["ready"], source["working"]) == (jobs.MANY, 0, 0)


@pytest.mark.parametrize("mode", ["copy", "move"])
async def test_an_album_cut_short_by_a_restart_goes_whole(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str
) -> None:
    """Half of it was in the library then, and it was refused as being there already."""
    old, new = tmp_path / "share" / "old", tmp_path / "share" / "new"
    album(old / "Band" / "Long", "Long", "rel-1", 120)
    client = await service(aiohttp_client, tmp_path, mode)
    assert (await client.post("/api/libraries/1/move", json={})).status == 202
    for _ in range(600):
        if len(list(new.rglob("*.mp3"))) > 3:
            break
        await asyncio.sleep(0.01)
    await client.close()
    config = Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=(tmp_path / "share",))
    again = await aiohttp_client(
        create_app(config, cost=Scrypt(n=2**10), breach_check=never_breached)
    )
    await again.post("/api/login", json={"password": "a fairly long test passphrase"})
    await idle(again)
    assert len(list((new / "Band" / "2001 - Long").glob("*.mp3"))) == 120
    assert not list(new.rglob(".*"))
    held = (await said(again, "/api/libraries/2/sources"))["sources"][0]
    assert (held["stuck"], held["ready"]) == (0, 0)
    # And one undo is enough to have it as it was.
    job = next(j["id"] for j in again.app[JOBS_KEY].all() if j["kind"] == "apply")
    assert (await posted(again, f"/api/jobs/{job}/undo", {}))[0] == 202
    assert len(list((old / "Band" / "Long").glob("*.mp3"))) == 120
    assert not list(new.iterdir())


async def test_the_last_album_of_a_cancelled_move_cut_off_is_put_back(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """All its files were in the library already, and the folder they came from was empty: that
    is no disk that went away."""
    old, new = tmp_path / "share" / "old", tmp_path / "share" / "new"
    album(old / "Band" / "Tide", "Tide", "rel-1", 3)
    before = sorted(p.relative_to(old).as_posix() for p in old.rglob("*"))
    client = await service(aiohttp_client, tmp_path, "move")
    assert (await client.post("/api/libraries/1/move", json={})).status == 202
    await idle(client)
    assert len(list(new.rglob("*.mp3"))) == 3 and not list(old.iterdir())
    # As the service would be told next, were it not stopped, and the job cancelled just then.
    [job] = [j["id"] for j in client.app[JOBS_KEY].all() if j["kind"] == "apply"]
    conn = client.app[JOBS_KEY].conn
    conn.execute("UPDATE jobs SET state = 'cancelled' WHERE id = ?", (job,))
    conn.execute("UPDATE units SET state = 'pending', result = NULL WHERE job_id = ?", (job,))
    conn.execute("UPDATE files SET library_id = 1, folder = 'Band/Tide' WHERE library_id = 2")
    await client.close()
    config = Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=(tmp_path / "share",))
    again = await aiohttp_client(
        create_app(config, cost=Scrypt(n=2**10), breach_check=never_breached)
    )
    async with asyncio.timeout(15):
        while len(list(old.rglob("*.mp3"))) < 3 or list(new.iterdir()):
            await asyncio.sleep(0.05)
    assert sorted(p.relative_to(old).as_posix() for p in old.rglob("*")) == before
    await idle(again)
