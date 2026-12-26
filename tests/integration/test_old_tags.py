# SPDX-License-Identifier: GPL-3.0-or-later
"""Clearing tags other programs left (decision 0056): listed for chosen albums, cleared
through the preview, and returned by Put back, with the real workers on generated files."""

import asyncio
import hashlib
import json
import shutil
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient
from answers_for_tests import in_library
from mediafile import MediaFile
from mutagen.flac import FLAC
from mutagen.id3 import COMM, ID3, TXXX

from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.config import Config
from gexis_curator.proposals import MATCH_KEY
from gexis_curator.tags import read_by, read_file

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
AUDIO = Path(__file__).parents[1] / "fixtures" / "free" / "silence"


async def never_breached(_password: str) -> bool:
    return False


def album(folder: Path) -> None:
    """An MP3 and a FLAC, each with a title, a comment and tags a ripper and a tagger left."""
    folder.mkdir(parents=True)
    shutil.copyfile(AUDIO / "silence.mp3", folder / "01.mp3")
    shutil.copyfile(AUDIO / "silence.flac", folder / "02.flac")
    for name, title in (("01.mp3", "One"), ("02.flac", "Two")):
        media = MediaFile(str(folder / name))
        media.title, media.album, media.track, media.comments = title, "Tapes", int(name[1]), "Kept"
        media.save()
    id3: Any = ID3(str(folder / "01.mp3"))  # type: ignore[no-untyped-call]
    id3.add(TXXX(encoding=3, desc="Tagging time", text=["2014-03-02T21:40:11"]))  # type: ignore[no-untyped-call]
    id3.add(COMM(encoding=3, lang="eng", desc="iTunNORM", text=[" 00000310"]))  # type: ignore[no-untyped-call]
    id3.save()
    flac: Any = FLAC(str(folder / "02.flac"))  # type: ignore[no-untyped-call]
    flac["RIPPING TOOL"] = "EAC"
    flac["DISCOGS_RELEASE_ID"] = "4417630"
    flac["ORIGINALYEAR"] = "1977"
    flac.save()


def sums(folder: Path) -> dict[str, str]:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.iterdir())}


@pytest.fixture
async def client(aiohttp_client: ClientMaker, tmp_path: Path) -> Client:
    music = tmp_path / "music"
    album(music / "Tapes")
    plain = music / "Plain"
    plain.mkdir(parents=True)
    shutil.copyfile(AUDIO / "silence.mp3", plain / "01.mp3")
    (tmp_path / "config").mkdir()
    config = Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=(music,))
    client = await aiohttp_client(
        create_app(config, cost=Scrypt(n=2**10), breach_check=never_breached)
    )
    password = "a fairly long test passphrase"
    await client.post("/api/setup", json={"password": password, "again": password})
    body = {"folder": str(music), "mode": "inplace", "copy_to": None, "players": ["lyrion"]}
    assert (await client.post("/api/libraries", json=body)).status == 201
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    return client


async def idle(client: Client) -> None:
    for _ in range(600):
        if not client.app[JOBS_KEY].runnable():
            return
        await asyncio.sleep(0.05)
    raise TimeoutError


def test_only_tags_the_curator_doesnt_know_are_old(tmp_path: Path) -> None:
    album(tmp_path / "A")
    # TSSE, the encoder's settings, is in the test files from the start.
    assert sorted(read_file(tmp_path / "A" / "01.mp3")["other"]) == [
        "COMM:iTunNORM:eng",
        "TSSE",
        "TXXX:Tagging time",
    ]
    assert sorted(read_file(tmp_path / "A" / "02.flac")["other"]) == [
        "DISCOGS_RELEASE_ID",
        "ORIGINALYEAR",
        "RIPPING TOOL",
    ]


def test_tags_mediafile_writes_are_not_old(tmp_path: Path) -> None:
    """mediafile writes YEAR beside every Vorbis date, and reads it when DATE is missing; its
    link is ID3's WXXX frame with no description. Neither is another program's tag."""
    shutil.copyfile(AUDIO / "silence.flac", tmp_path / "a.flac")
    shutil.copyfile(AUDIO / "silence.mp3", tmp_path / "a.mp3")
    for name in ("a.flac", "a.mp3"):
        media = MediaFile(str(tmp_path / name))
        media.year, media.month, media.day = 1999, 3, 4
        media.url = "https://example.invalid/album"
        media.save()
    flac: Any = FLAC(str(tmp_path / "a.flac"))  # type: ignore[no-untyped-call]
    assert flac["YEAR"] == ["1999"]
    assert read_file(tmp_path / "a.flac")["other"] == {}
    id3: Any = ID3(str(tmp_path / "a.mp3"))  # type: ignore[no-untyped-call]
    assert "WXXX:" in id3
    # TSSE, the encoder's settings, is in the test file from the start.
    assert sorted(read_file(tmp_path / "a.mp3")["other"]) == ["TSSE"]


def test_what_players_do_with_a_tag_goes_by_its_name() -> None:
    # Vorbis names and ID3 descriptions in any case; an ID3 comment in any language.
    assert read_by("originalyear") == read_by("ORIGINALYEAR") != []
    assert read_by("txxx:year") == read_by("TXXX:YEAR") != []
    assert read_by("COMM:iTunNORM:XXX") == read_by("COMM:iTunNORM:eng") != []
    assert read_by("RIPPING TOOL") == read_by("TXXX:Tagging time") == []


async def test_old_tags_are_listed_cleared_and_put_back(client: Client, tmp_path: Path) -> None:
    here = tmp_path / "music" / "Tapes"
    before = sums(here)
    listed = await (
        await client.post("/api/libraries/1/old-tags", json={"folders": ["Tapes", "Plain"]})
    ).json()
    assert listed["keep"] == []
    assert {t["name"]: (t["files"], t["albums"]) for t in listed["tags"]} == {
        "COMM:iTunNORM:eng": (1, 1),
        "DISCOGS_RELEASE_ID": (1, 1),
        "ORIGINALYEAR": (1, 1),
        "RIPPING TOOL": (1, 1),
        "TSSE": (2, 2),
        "TXXX:Tagging time": (1, 1),
    }
    assert {t["name"]: t["example"] for t in listed["tags"]}["RIPPING TOOL"] == "EAC"
    # What players were seen doing with each (Finding 014): none read a rip log's tool.
    seen = {t["name"]: t["read_by"] for t in listed["tags"]}
    assert seen["ORIGINALYEAR"] == read_by("ORIGINALYEAR")
    assert seen["ORIGINALYEAR"][0].startswith("Lyrion shows it as the year")
    assert seen["RIPPING TOOL"] == seen["TXXX:Tagging time"] == []
    # Lyrion shows ORIGINALYEAR even over the curator's date: offered ticked (George, 19
    # December 2026); iTunes' Sound Check only where there's no ReplayGain: unticked.
    over = {t["name"]: t["over"] for t in listed["tags"]}
    assert over["ORIGINALYEAR"] and not over["COMM:iTunNORM:eng"] and not over["RIPPING TOOL"]

    clear = ["COMM:iTunNORM:eng", "RIPPING TOOL", "TXXX:Tagging time"]
    keep = ["DISCOGS_RELEASE_ID", "ORIGINALYEAR"]
    response = await client.post(
        "/api/libraries/1/edit",
        json={"folders": ["Tapes"], "album": {}, "clean": clear, "keep": keep},
    )
    assert response.status == 202
    await idle(client)
    found = client.app[MATCH_KEY].proposals.find(1, "Tapes")
    assert found is not None and found["state"] == "applied"
    assert {c["file"]: c.get("drop") for c in found["chosen"]["changes"]} == {
        "01.mp3": ["COMM:iTunNORM:eng", "TXXX:Tagging time"],
        "02.flac": ["RIPPING TOOL"],
    }
    # What was left unticked is remembered.
    again = await (
        await client.post("/api/libraries/1/old-tags", json={"folders": ["Tapes"]})
    ).json()
    assert again["keep"] == keep

    assert list(read_file(here / "01.mp3")["other"]) == ["TSSE"]
    assert read_file(here / "02.flac")["other"] == {
        "DISCOGS_RELEASE_ID": "4417630",
        "ORIGINALYEAR": "1977",
    }
    kept: dict[str, Any] = {
        n: (MediaFile(str(here / n)).title, MediaFile(str(here / n)).comments)
        for n in ("01.mp3", "02.flac")
    }
    assert kept == {"01.mp3": ("One", "Kept"), "02.flac": ("Two", "Kept")}

    done = client.app[MATCH_KEY].proposals.find(1, "Tapes")
    assert done is not None and done["state"] == "applied"
    job = done["detail"]["applied_by"]
    assert (await client.post(f"/api/jobs/{job}/undo", json={})).status == 202
    await idle(client)
    assert sums(here) == before


async def test_an_album_without_the_tags_is_left_as_it_was(client: Client) -> None:
    response = await client.post(
        "/api/libraries/1/edit",
        json={"folders": ["Plain"], "album": {}, "clean": ["RIPPING TOOL"]},
    )
    assert response.status == 202
    job = (await response.json())["job"]["id"]
    await idle(client)
    results = {u["subject"]: u["result"] for u in client.app[JOBS_KEY].results(job)}
    assert results["Plain"]["state"] == "no old tags"
    assert client.app[MATCH_KEY].proposals.find(1, "Plain") is None


async def test_the_names_to_clear_are_checked(client: Client) -> None:
    for clean in (["x" * 201], [""], [3]):
        response = await client.post(
            "/api/libraries/1/edit", json={"folders": ["Tapes"], "album": {}, "clean": clean}
        )
        assert response.status == 422


async def test_home_has_the_librarys_facts(client: Client) -> None:
    # Home's facts (decision 0056), from the check's index: of the albums Library shows, not
    # of those still in Identify.
    facts = await (await client.get("/api/libraries/1/facts")).json()
    assert (facts["albums"], facts["tracks"], facts["formats"]) == (0, 0, [])
    in_library(client)
    facts = await (await client.get("/api/libraries/1/facts")).json()
    assert (facts["albums"], facts["tracks"], facts["read"]) == (2, 3, 3)
    assert facts["formats"] == [{"format": "MP3", "n": 2}, {"format": "FLAC", "n": 1}]
    assert (facts["lossless"], facts["lyrics"]["notlooked"], facts["old"]) == (1, 3, 3)
    assert facts["analysed"] == 0 and facts["median_bpm"] is None
    assert [b["band"] for b in facts["tempo"]] == [
        "Under 80",
        "80 to 99",
        "100 to 119",
        "120 to 139",
        "140 to 159",
        "160 to 179",
        "180 and over",
    ]


async def test_home_counts_every_key_moods_and_where_lyrics_stand(client: Client) -> None:
    # rc.10 findings: keys in any notation under their key, Instrumental out of the moods,
    # and tracks without lyrics told apart, from the files and the lyrics look-up.
    in_library(client)
    conn = client.app[MATCH_KEY].libraries.conn
    files = conn.execute(
        "SELECT folder, name, extra FROM files WHERE library_id = 1 ORDER BY folder, name"
    ).fetchall()
    assert [f[0] for f in files] == ["Plain", "Tapes", "Tapes"]
    given = [
        # No voice, by the sound analysis.
        {"key": "Am", "mood": ["Relaxed", "Instrumental"], "lyrics": ""},
        {"key": "8A", "mood": ["Happy"], "lyrics": "synced"},
        # Found by the look-up below, not in the file yet.
        {"key": "Fmaj7", "mood": ["happy"], "lyrics": ""},
    ]
    for (folder, name, extra), more in zip(files, given, strict=True):
        conn.execute(
            "UPDATE files SET extra = ? WHERE library_id = 1 AND folder = ? AND name = ?",
            (json.dumps({**json.loads(extra), **more}), folder, name),
        )
    conn.execute("UPDATE folders SET named = NULL")
    conn.execute(
        "INSERT INTO lyrics (library_id, folder, state, result, looked)"
        " VALUES (1, 'Tapes', 'proposed', ?, '2026-12-18T10:00:00Z')",
        (json.dumps({files[1][1]: {"state": "kept"}, files[2][1]: {"state": "synced"}}),),
    )
    # Found and waiting to be written while an edit holds it.
    proposals = client.app[MATCH_KEY].proposals
    chosen: dict[str, Any] = {"release": None, "changes": [], "lyrics": True}
    proposals.keep(1, "Tapes", "edited", [], chosen, {}, None)
    facts = await (await client.get("/api/libraries/1/facts")).json()
    assert facts["lyrics"] == {
        "synced": 1,
        "plain": 0,
        "instrumental": 1,
        "waiting": 1,
        "notfound": 0,
        "notlooked": 0,
    }
    assert facts["moods"] == [{"mood": "Happy", "n": 2}, {"mood": "Relaxed", "n": 1}]
    grid = facts["keygrid"]
    assert [c["name"] for c in grid] == [
        "C", "C♯", "D", "E♭", "E", "F", "F♯", "G", "A♭", "A", "B♭", "B"
    ]  # fmt: skip
    assert (grid[9]["minor"], grid[9]["spelt"]["minor"], grid[9]["major"]) == (2, ["8A", "Am"], 0)
    assert (facts["major"], facts["minor"], facts["keys_other"]) == (0, 2, 1)
    # The Library's filters get each album's counts, not its files' names.
    listed = (await (await client.get("/api/libraries/1/albums")).json())["albums"]
    albums = {a["folder"]: a for a in listed}
    assert albums["Plain"]["words"] == {
        "instrumental": 1,
        "waiting": 0,
        "notfound": 0,
        "notlooked": 0,
    }
    assert albums["Tapes"]["words"] == {
        "instrumental": 0,
        "waiting": 1,
        "notfound": 0,
        "notlooked": 0,
    }
    assert albums["Tapes"]["looked"] == {"state": "proposed", "instrumental": 0}
    assert "unlyriced" not in albums["Tapes"] and "voiceless" not in albums["Plain"]
    # With nothing waiting to write it (undone or discarded), to be looked up again.
    found = proposals.find(1, "Tapes")
    assert found is not None
    proposals.forget(found["id"])
    facts = await (await client.get("/api/libraries/1/facts")).json()
    assert facts["lyrics"]["waiting"] == 0 and facts["lyrics"]["notlooked"] == 1
    listed = (await (await client.get("/api/libraries/1/albums")).json())["albums"]
    tapes = next(a for a in listed if a["folder"] == "Tapes")
    assert tapes["words"]["waiting"] == 0 and tapes["words"]["notlooked"] == 1


async def test_an_album_in_disc_folders_is_one_album(client: Client, tmp_path: Path) -> None:
    """Asked for by itself, its old tags are found (rc.29 findings: none were); and the
    health report counts it once, with no disc missing though its tags name none."""
    for disc in ("CD1", "CD2"):
        album(tmp_path / "music" / "Set" / disc)
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    answer = await client.post("/api/libraries/1/old-tags", json={"folders": ["Set"]})
    tags = {t["name"]: t for t in (await answer.json())["tags"]}
    assert (tags["RIPPING TOOL"]["files"], tags["RIPPING TOOL"]["albums"]) == (2, 1)
    assert tags["RIPPING TOOL"]["example"] == "EAC"
    body = {"folders": ["Set"], "album": {}, "clean": ["RIPPING TOOL"], "keep": []}
    assert (await client.post("/api/libraries/1/edit", json=body)).status == 202
    await idle(client)
    for disc in ("CD1", "CD2"):
        held: Any = FLAC(str(tmp_path / "music" / "Set" / disc / "02.flac"))  # type: ignore[no-untyped-call]
        assert "RIPPING TOOL" not in held
    report = await (await client.get("/api/libraries/1/report")).json()
    report = report.get("report") or report
    assert report["summary"]["albums"] == 3
    by_name = {s["section"]: s["findings"] for s in report["sections"]}
    assert [f for f in by_name["tracks"] if f["album"].startswith("Set")] == []
    # Found by a track's title, and shown with its first disc's cover.
    (tmp_path / "music" / "Set" / "CD1" / "cover.jpg").write_bytes(b"\xff\xd8\xff\xe0 made up")
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    found = await (await client.get("/api/libraries/1/albums/search?q=two")).json()
    assert set(found["found"]) == {"Tapes", "Set"}
    shown = await (await client.get("/api/libraries/1/album?folder=Set")).json()
    assert shown["cover_file"] == "cover.jpg" and shown["added"]


async def test_any_number_of_albums_at_once(client: Client) -> None:
    """More than 5,000 albums, and lists longer than the megabyte aiohttp takes by itself, were
    refused: every action for all of a very large library's albums."""
    many = [
        f"Somebody/19{n % 100:02d} - An album with a name of the usual length {n}"
        for n in range(20000)
    ]
    assert len(json.dumps(many)) > 1024**2
    answer = await client.post("/api/libraries/1/old-tags", json={"folders": [*many, "Tapes"]})
    assert answer.status == 200
    found = (await answer.json())["tags"]
    assert {t["albums"] for t in found} == {1} and "RIPPING TOOL" in {t["name"] for t in found}
    # Where no one is logged in, a request stays as small as it was.
    async with client.session.post(client.make_url("/api/login"), json={"password": many}) as big:
        assert big.status == 413
        assert "at once" in (await big.json())["message"]


async def test_what_a_bar_says_is_what_library_shows(client: Client, tmp_path: Path) -> None:
    """An album of disc folders is one, in every count; one with a picture in its tracks has a
    cover, whether or not the picture says it is the front; and tracks kept together have no
    year."""
    root = tmp_path / "music"
    for disc in ("CD1", "CD2"):
        album(root / "Set" / disc)
    (root / "Set" / "CD1" / "cover.jpg").write_bytes(b"jpg")
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    in_library(client)
    conn = client.app[MATCH_KEY].libraries.conn
    # As an M4A file's picture, which says nothing of what it shows.
    conn.execute("UPDATE files SET images = 1, front = 0 WHERE folder = 'Plain'")
    conn.execute(
        "UPDATE files SET tags = json_set(tags, '$.year', iif(folder = 'Tapes', 1994, 2012))"
    )
    conn.execute("UPDATE folders SET named = NULL")
    client.app[MATCH_KEY].libraries.touched(1)
    chosen = {"release": "rel-Tapes", "changes": []}
    client.app[MATCH_KEY].proposals.keep(
        1, "Tapes", "applied", [], chosen, {"collection": True, "added": True}, None
    )
    facts = await (await client.get("/api/libraries/1/facts")).json()
    listed = (await (await client.get("/api/libraries/1/albums")).json())["albums"]
    shown = [a for a in listed if a["place"] == "library"]
    counts = (await (await client.get("/api/libraries")).json())["libraries"][0]["counts"]
    assert (facts["albums"], counts["albums"], len(shown)) == (3, 3, 3)
    assert facts["covers"] == sum(1 for a in shown if a["cover_file"] or a["embedded"]) == 2
    years = [a["year"] for a in shown if a["year"]]
    assert facts["decades"] == [{"decade": 2010, "albums": len(years)}] and len(years) == 2
