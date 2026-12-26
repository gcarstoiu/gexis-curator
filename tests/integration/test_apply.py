# SPDX-License-Identifier: GPL-3.0-or-later
"""Applying the preview and undoing it over HTTP, with the real workers, on generated
files in several formats (Phase 6, criteria 1, 3, 4 and 5)."""

import asyncio
import hashlib
import os
import shutil
import stat
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import mutagen.id3
import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient
from mediafile import MediaFile

from gexis_curator import writing
from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.config import Config
from gexis_curator.proposals import MATCH_KEY

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
AUDIO = Path(__file__).parents[1] / "fixtures" / "free" / "silence"
FILES = {
    "a.mp3": "silence.mp3",
    "b.flac": "silence.flac",
    "c.ogg": "silence.ogg",
    "d.m4a": "silence.m4a",
    "e.opus": "silence.opus",
    "f.wv": "silence.wv",
}
NEW = "Band/2020 - Mixed Up"


async def never_breached(_password: str) -> bool:
    return False


def album(folder: Path) -> None:
    folder.mkdir(parents=True)
    for number, (name, source) in enumerate(FILES.items(), 1):
        shutil.copyfile(AUDIO / source, folder / name)
        media = MediaFile(str(folder / name))
        media.title, media.album, media.track = name[0], "Mixed", number
        media.save()
    (folder / "booklet.txt").write_text("liner notes")


def proposal_changes(old: str) -> list[dict[str, Any]]:
    return [
        {
            "file": name,
            "tags": [
                {"field": "title", "from": name[0], "to": name[0].upper() + "lpha"},
                {"field": "album", "from": "Mixed", "to": "Mixed Up"},
                {"field": "albumartist", "from": None, "to": "Band"},
            ],
            "path": {
                "from": f"{old}/{name}",
                "to": f"{NEW}/{number:02d} {name[0].upper()}lpha{Path(name).suffix}",
            },
        }
        for number, name in enumerate(FILES, 1)
    ]


async def setup(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str = "inplace"
) -> tuple[Client, Path]:
    music, copies = tmp_path / "music", tmp_path / "clean"
    album(music / "Mixed")
    copies.mkdir()
    (tmp_path / "config").mkdir()
    config = Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=(music, copies))
    client = await aiohttp_client(
        create_app(config, cost=Scrypt(n=2**10), breach_check=never_breached)
    )
    password = "a fairly long test passphrase"
    await client.post("/api/setup", json={"password": password, "again": password})
    body = {
        "folder": str(music),
        "mode": mode,
        "copy_to": str(copies) if mode == "copy" else None,
        "players": ["lyrion"],
    }
    assert (await client.post("/api/libraries", json=body)).status == 201
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    chosen = {"release": "rel-1", "changes": proposal_changes("Mixed"), "cover": None}
    client.app[MATCH_KEY].proposals.keep(1, "Mixed", "edited", [], chosen, {}, None)
    return client, music


async def idle(client: Client) -> None:
    for _ in range(600):
        if not client.app[JOBS_KEY].runnable():
            return
        await asyncio.sleep(0.05)
    raise TimeoutError


def snapshot(folder: Path) -> dict[str, str]:
    return {
        p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


def audio(folder: Path) -> dict[str, str]:
    return {
        p.suffix: writing.examine(p).digest
        for p in folder.rglob("*")
        if p.is_file() and p.suffix != ".txt"
    }


async def results(client: Client, job: int) -> list[dict[str, Any]]:
    return client.app[JOBS_KEY].results(job)


async def test_new_folders_are_readable_as_the_library_is(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """George, 16 December 2026: an applied album's new folder was drwx------ beside the
    library's drwxrwxrwx folders. The service runs with umask 077, as __main__ sets it, and
    its workers inherit it; what they make in a library takes the library's permissions."""
    was = os.umask(0o077)
    try:
        client, music = await setup(aiohttp_client, tmp_path)
        os.chmod(music, 0o777)
        for file in (music / "Mixed").iterdir():
            os.chmod(file, 0o666)
        await client.post("/api/libraries/1/apply", json={})
        await idle(client)
        new = music / NEW
        assert stat.S_IMODE((music / "Band").stat().st_mode) == 0o777
        assert stat.S_IMODE(new.stat().st_mode) == 0o777
        assert {stat.S_IMODE(p.stat().st_mode) for p in new.iterdir()} == {0o666}
    finally:
        os.umask(was)


async def test_apply_then_undo_gives_every_file_back(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client, music = await setup(aiohttp_client, tmp_path)
    before, sound = snapshot(music), audio(music)

    response = await client.post("/api/libraries/1/apply", json={})
    assert response.status == 202
    job = (await response.json())["job"]["id"]
    await idle(client)
    [unit] = await results(client, job)
    assert unit["result"]["state"] == "applied", unit
    assert unit["result"]["written"] == 6 and unit["result"]["renamed"] == 6
    new = music / NEW
    assert sorted(p.name for p in new.iterdir()) == sorted(
        [f"{n:02d} {name[0].upper()}lpha{Path(name).suffix}" for n, name in enumerate(FILES, 1)]
        + ["booklet.txt"]
    )
    assert not (music / "Mixed").exists()
    assert MediaFile(str(new / "01 Alpha.mp3")).album == "Mixed Up"
    assert audio(music) == sound  # the audio itself never changed
    listed = await (await client.get("/api/libraries/1/proposals")).json()
    assert [(p["folder"], p["state"]) for p in listed["proposals"]] == [(NEW, "applied")]
    space = await (await client.get("/api/undo")).json()
    assert space["albums"] == 1 and space["jobs"] == {str(job): {"albums": 1}}
    assert 0 < space["bytes"] < 200_000

    response = await client.post(f"/api/jobs/{job}/undo", json={})
    assert response.status == 202
    undo = (await response.json())["job"]["id"]
    await idle(client)
    [unit] = await results(client, undo)
    assert unit["result"] == {"state": "undone", "left": []}
    assert snapshot(music) == before  # byte for byte, under the old names
    assert not (music / "Band").exists()
    listed = await (await client.get("/api/libraries/1/proposals")).json()
    # Nothing waits to be written again (decision 0082): it had no proposal before its edit.
    assert listed["proposals"] == []
    assert (await client.post(f"/api/jobs/{job}/undo", json={})).status == 409
    # What was put back is forgotten, its images too: beside the jobs, once the Undo has ended.
    for _ in range(100):
        space = await (await client.get("/api/undo")).json()
        if not space["bytes"]:
            break
        await asyncio.sleep(0.05)
    assert space == {"bytes": 0, "albums": 0, "jobs": {}}


async def test_a_check_follows_what_wrote_into_the_library(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """George, decision 0065: Home and the health report stay current without a check
    started by hand. An apply that wrote is followed by a check of its library, in its
    group, and so is putting it back."""
    client, _music = await setup(aiohttp_client, tmp_path)
    jobs = client.app[JOBS_KEY]
    job = (await (await client.post("/api/libraries/1/apply", json={})).json())["job"]["id"]

    async def check_after(after: int) -> dict[str, Any]:
        for _ in range(200):
            found = [
                j for j in jobs.all() if j["kind"] == "scan" and j["params"].get("group") == after
            ]
            if found and found[0]["state"] == "finished" and not jobs.runnable():
                return found[0]
            await asyncio.sleep(0.05)
        raise TimeoutError

    scan = await check_after(job)
    report = [
        j for j in jobs.all() if j["kind"] == "report" and j["params"].get("group") == scan["id"]
    ]
    assert report and report[0]["state"] == "finished"
    undo = (await (await client.post(f"/api/jobs/{job}/undo", json={})).json())["job"]["id"]
    assert (await check_after(undo))["library"] == "1"
    # A job that wrote nothing is followed by nothing.
    before = len(jobs.all())
    nothing = client.app[JOBS_KEY].add("1", "apply", [], {"library": 1, "albums": 0})
    await idle(client)
    await asyncio.sleep(0.3)
    assert [j["kind"] for j in jobs.all()[: len(jobs.all()) - before]] == ["apply"]
    assert jobs.get(nothing) is not None


async def test_undo_works_after_a_restart(aiohttp_client: ClientMaker, tmp_path: Path) -> None:
    client, music = await setup(aiohttp_client, tmp_path)
    before = snapshot(music)
    job = (await (await client.post("/api/libraries/1/apply", json={})).json())["job"]["id"]
    await idle(client)
    await client.close()
    config = Config(
        8484, tmp_path / "config", tmp_path / "no-ui", folders=(music, tmp_path / "clean")
    )
    again = await aiohttp_client(
        create_app(config, cost=Scrypt(n=2**10), breach_check=never_breached)
    )
    password = "a fairly long test passphrase"
    assert (await again.post("/api/login", json={"password": password})).status == 200
    assert (await again.post(f"/api/jobs/{job}/undo", json={})).status == 202
    await idle(again)
    assert snapshot(music) == before


async def test_a_file_changed_since_the_match_stops_the_album(
    aiohttp_client: ClientMaker, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    client, music = await setup(aiohttp_client, tmp_path)
    media = MediaFile(str(music / "Mixed" / "c.ogg"))
    media.title = "edited elsewhere"
    media.save()
    before = snapshot(music)
    job = (await (await client.post("/api/libraries/1/apply", json={})).json())["job"]["id"]
    await idle(client)
    [unit] = await results(client, job)
    assert unit["result"]["state"] == "not applied"
    assert "c.ogg changed since" in unit["result"]["reason"]
    assert snapshot(music) == before
    # The reason is in the log too, for the diagnostics (George's rc.15 diagnostics).
    said = {r.getMessage(): r.levelname for r in caplog.records}
    one = next(m for m in said if f"Job {job} (rename)" in m)
    assert "not written: c.ogg changed since" in one and said[one] == "INFO"
    # And one warning for all of them, with how many for each reason (rc.28 findings).
    assert [m for m, level in said.items() if level == "WARNING"] == [
        f"Job {job} finished: rename 1 album, 1 not written, 0 failed (1 changed since identified)"
    ]
    listed = await (await client.get("/api/libraries/1/proposals")).json()
    assert listed["proposals"][0]["state"] == "edited"


async def test_undo_leaves_a_file_changed_after_it_was_written(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client, music = await setup(aiohttp_client, tmp_path)
    job = (await (await client.post("/api/libraries/1/apply", json={})).json())["job"]["id"]
    await idle(client)
    media = MediaFile(str(music / NEW / "02 Blpha.flac"))
    media.comments = "a player wrote this"
    media.save()
    undo = (await (await client.post(f"/api/jobs/{job}/undo", json={})).json())["job"]["id"]
    await idle(client)
    [unit] = await results(client, undo)
    assert unit["result"]["state"] == "partly undone"
    assert unit["result"]["left"] == [
        "02 Blpha.flac changed since it was written, so it was left as it is."
    ]
    assert (music / NEW / "02 Blpha.flac").exists()
    assert (music / "Mixed" / "a.mp3").exists()


async def test_a_clean_copy_leaves_the_originals_and_undo_removes_it(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client, music = await setup(aiohttp_client, tmp_path, mode="copy")
    before = snapshot(music)
    job = (await (await client.post("/api/libraries/1/apply", json={})).json())["job"]["id"]
    await idle(client)
    [unit] = await results(client, job)
    assert unit["result"]["state"] == "applied", unit
    copies = tmp_path / "clean"
    assert snapshot(music) == before
    assert (copies / NEW / "booklet.txt").exists()
    assert MediaFile(str(copies / NEW / "04 Dlpha.m4a")).title == "Dlpha"
    # Each track once, under its new name, and the booklet: the old names never follow.
    assert sorted(p.name for p in (copies / NEW).iterdir()) == sorted(
        ["booklet.txt", *(c["path"]["to"].split("/")[-1] for c in proposal_changes("Mixed"))]
    )
    assert audio(copies) == audio(music)
    await client.post(f"/api/jobs/{job}/undo", json={})
    await idle(client)
    assert list(copies.iterdir()) == []
    assert snapshot(music) == before


async def test_a_copy_in_another_library_follows_its_settings(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client, _music = await setup(aiohttp_client, tmp_path, mode="copy")
    copies = tmp_path / "clean"
    conn = client.app[MATCH_KEY].libraries.conn
    conn.execute(
        "UPDATE library_profiles SET id3 = '2.3'"
        " WHERE id = (SELECT profile_id FROM libraries WHERE id = 2)"
    )
    job = (await (await client.post("/api/libraries/1/apply", json={})).json())["job"]["id"]
    await idle(client)
    written = mutagen.id3.ID3(str(copies / NEW / "01 Alpha.mp3"))  # type: ignore[no-untyped-call]
    assert written.version[:2] == (2, 3)
    # The library the copy went into is checked by itself; the originals, unchanged, not.
    jobs = client.app[JOBS_KEY]
    for _ in range(200):
        after = [j for j in jobs.all() if j["kind"] == "scan" and j["params"].get("group") == job]
        if after and not jobs.runnable():
            break
        await asyncio.sleep(0.05)
    assert [j["library"] for j in after] == ["2"]
    assert NEW in client.app[MATCH_KEY].libraries.folders(2)


def named(client: Client) -> None:
    """The album waiting in the preview (decision 0079: a Library action's), each file with
    what its name is made from."""
    found = client.app[MATCH_KEY].proposals.all(1)[0]
    changes = [
        {
            **c,
            "names": {
                "albumartist": "Band",
                "album": "Mixed Up",
                "year": 2020,
                "track": number,
                "title": c["file"][0].upper() + "lpha",
            },
        }
        for number, c in enumerate(found["chosen"]["changes"], 1)
    ]
    chosen = {**found["chosen"], "changes": changes}
    client.app[MATCH_KEY].proposals.keep(1, "Mixed", "edited", [], chosen, {}, None)


async def paths(client: Client) -> list[str]:
    found = client.app[MATCH_KEY].proposals.all(1)[0]
    return [c["path"]["to"] for c in found["chosen"]["changes"]]


async def test_new_names_rename_the_preview_without_asking_again(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """ph-first-release: a new template reworks the albums waiting in the preview, and applying
    writes the names it gives."""
    client, music = await setup(aiohttp_client, tmp_path)
    named(client)
    template = "%albumartist%/%album%/%track% - %title%"
    response = await client.post("/api/libraries/1/template", json={"template": template})
    assert response.status == 200, await response.text()
    assert (await response.json())["reshaped"] == 1
    assert (await paths(client))[0] == "Band/Mixed Up/01 - Alpha.mp3"
    await client.post("/api/libraries/1/apply", json={})
    await idle(client)
    assert (music / "Band" / "Mixed Up" / "02 - Blpha.flac").exists()
    assert not (music / "Mixed").exists() or not any((music / "Mixed").glob("*.flac"))


@pytest.mark.parametrize(
    ("template", "fault"),
    [
        ("", "empty"),
        ("%genre%/%title%", "unknown"),
        ("%albumartist%/%title%/%track%", "split"),
        ("%albumartist%/%album%", "clash"),
    ],
)
async def test_names_that_can_t_be_used_are_refused(
    aiohttp_client: ClientMaker, tmp_path: Path, template: str, fault: str
) -> None:
    client, _music = await setup(aiohttp_client, tmp_path)
    named(client)
    before = await paths(client)
    response = await client.post("/api/libraries/1/template", json={"template": template})
    assert (response.status, (await response.json())["error"]) == (422, fault)
    assert await paths(client) == before


async def test_the_default_names_come_back(aiohttp_client: ClientMaker, tmp_path: Path) -> None:
    client, _music = await setup(aiohttp_client, tmp_path)
    named(client)
    await client.post("/api/libraries/1/template", json={"template": "%album%/%title%"})
    assert (await paths(client))[0] == "Mixed Up/Alpha.mp3"
    response = await client.post("/api/libraries/1/template", json={"template": None})
    assert response.status == 200
    assert (await paths(client))[0] == "Band/2020 - Mixed Up/01 Alpha.mp3"
    library = client.app[MATCH_KEY].libraries.get(1)
    assert library is not None and library["template"] is None


async def test_put_back_follows_how_an_album_was_written_after_the_mode_changes(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """ph-first-release: an album copied before the library turned to moving its albums is put
    back by removing the copy, and its originals are never touched."""
    client, music = await setup(aiohttp_client, tmp_path, mode="copy")
    before = snapshot(music)
    job = (await (await client.post("/api/libraries/1/apply", json={})).json())["job"]["id"]
    await idle(client)
    copies = tmp_path / "clean"
    assert (copies / NEW / "booklet.txt").exists()
    response = await client.post("/api/libraries/1/mode", json={"mode": "move", "copy_to": None})
    assert response.status == 200, await response.text()
    library = client.app[MATCH_KEY].libraries.get(1)
    assert library is not None and (library["mode"], library["copy_to"]) == ("move", str(copies))
    await client.post(f"/api/jobs/{job}/undo", json={})
    await idle(client)
    assert list(copies.iterdir()) == []
    assert snapshot(music) == before


@pytest.mark.parametrize(
    ("body", "fault"),
    [
        ({"mode": "elsewhere", "copy_to": None}, "mode"),
        ({"mode": "move", "copy_to": None}, "copy_to"),
        ({"mode": "copy", "copy_to": None}, "copy_to"),
        ({"mode": "copy", "copy_to": "/elsewhere"}, "copy_to"),
        ({"mode": "copy", "copy_to": "OWN"}, "copy_to"),
    ],
)
async def test_what_a_mode_change_refuses(
    aiohttp_client: ClientMaker, tmp_path: Path, body: dict[str, Any], fault: str
) -> None:
    client, music = await setup(aiohttp_client, tmp_path)
    if body["copy_to"] == "OWN":
        body = {**body, "copy_to": str(music)}
    response = await client.post("/api/libraries/1/mode", json=body)
    assert (response.status, (await response.json())["error"]) == (422, fault)


async def test_a_running_job_holds_changes_back(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client, _music = await setup(aiohttp_client, tmp_path)
    client.app[JOBS_KEY].add("1", "apply", ["Mixed"], {"library": 1})
    response = await client.post("/api/libraries/1/template", json={"template": "%album%/%title%"})
    assert (response.status, (await response.json())["error"]) == (409, "busy")


async def test_clearing_undo_forgets_the_records(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client, _music = await setup(aiohttp_client, tmp_path)
    job = (await (await client.post("/api/libraries/1/apply", json={})).json())["job"]["id"]
    await idle(client)
    cleared = await (await client.post("/api/undo/clear", json={})).json()
    assert cleared == {"bytes": 0, "albums": 0}
    assert (await client.post(f"/api/jobs/{job}/undo", json={})).status == 409


@pytest.mark.parametrize("body", [{"proposals": [99]}, {}])
async def test_only_albums_in_the_preview_are_applied(
    aiohttp_client: ClientMaker, tmp_path: Path, body: dict[str, Any]
) -> None:
    client, _music = await setup(aiohttp_client, tmp_path)
    client.app[MATCH_KEY].proposals.set_state(1, "review")
    assert (await client.post("/api/libraries/1/apply", json=body)).status == 409


async def test_with_the_cover_art_archive_off_no_cover_is_fetched(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    client, music = await setup(aiohttp_client, tmp_path)
    proposals = client.app[MATCH_KEY].proposals
    found = proposals.all(1)[0]
    chosen = {**found["chosen"], "cover": {"url": "https://coverartarchive.org/x"}}
    proposals.keep(1, "Mixed", "edited", [], chosen, {}, None)
    assert (await client.post("/api/plugins/caa/switch", json={"on": False})).status == 200
    library = client.app[MATCH_KEY].libraries.get(1)
    assert library is not None
    # A cover is still wanted, but the Cover Art Archive leaves the order (Phase 15).
    assert client.app[MATCH_KEY].cover_sources(library["id"])["cover_order"] == []
    job = (await (await client.post("/api/libraries/1/apply", json={})).json())["job"]["id"]
    await idle(client)
    [unit] = await results(client, job)
    assert unit["result"]["state"] == "applied"
    assert unit["result"]["cover"] is None
    assert not any(p.suffix in (".jpg", ".png") for p in (music / NEW).iterdir())
