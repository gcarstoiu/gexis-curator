# SPDX-License-Identifier: GPL-3.0-or-later
"""Editing albums by hand, through the preview, apply and Put back, with the real workers
on generated files (Phase 12, decision 0040)."""

import asyncio
import hashlib
import shutil
import struct
import zlib
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient
from answers_for_tests import answer as answered
from mediafile import ImageType, MediaFile

from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.config import Config
from gexis_curator.editing import edit_album
from gexis_curator.proposals import MATCH_KEY, keep_hand, match_hooks

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
AUDIO = Path(__file__).parents[1] / "fixtures" / "free" / "silence"


async def never_breached(_password: str) -> bool:
    return False


def png(width: int, height: int) -> bytes:
    raw = b"".join(b"\x00" + b"\x40\x80\xc0" * width for _ in range(height))

    def chunk(kind: bytes, data: bytes) -> bytes:
        crc = struct.pack(">I", zlib.crc32(kind + data))
        return struct.pack(">I", len(data)) + kind + data + crc

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def tracks(folder: Path, **tags: Any) -> None:
    folder.mkdir(parents=True)
    for number, (name, source) in enumerate(
        (("01 intro.mp3", "silence.mp3"), ("02 untitled.flac", "silence.flac")), 1
    ):
        shutil.copyfile(AUDIO / source, folder / name)
        media = MediaFile(str(folder / name))
        media.album, media.track = "Garage Tapes", number
        for field, value in tags.items():
            setattr(media, field, value)
        media.save()


@pytest.fixture
async def client(aiohttp_client: ClientMaker, tmp_path: Path) -> Client:
    music = tmp_path / "music"
    tracks(music / "Garage Tapes", artist="Made-up Band")
    tracks(music / "Other", albumartist="Someone")
    tidy = music / "Band" / "2020 - Tidy"
    tidy.mkdir(parents=True)
    shutil.copyfile(AUDIO / "silence.mp3", tidy / "01 One.mp3")
    media = MediaFile(str(tidy / "01 One.mp3"))
    media.title, media.album, media.albumartist, media.year, media.track = (
        "One",
        "Tidy",
        "Band",
        2020,
        1,
    )
    media.save()
    (music / "Garage Tapes" / "Scans").mkdir()
    (music / "Garage Tapes" / "Scans" / "front.png").write_bytes(png(600, 600))
    (tmp_path / "outside.png").write_bytes(png(600, 600))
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


async def edit(client: Client, **body: Any) -> tuple[int, Any]:
    response = await client.post("/api/libraries/1/edit", json=body)
    data = await answered(response)
    await idle(client)
    return response.status, data


def proposal(client: Client, folder: str) -> dict[str, Any] | None:
    return client.app[MATCH_KEY].proposals.find(1, folder)


def tags(path: Path) -> dict[str, Any]:
    media = MediaFile(str(path))
    return {f: getattr(media, f) for f in ("title", "album", "albumartist", "year", "track")}


async def test_an_edit_waits_in_the_preview_then_is_written_and_put_back(
    client: Client, tmp_path: Path
) -> None:
    music = tmp_path / "music"
    before = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in (music / "Garage Tapes").iterdir()
        if p.is_file()
    }
    # Renamed as asked: an edit alone renames nothing (decision 0079).
    status, _data = await edit(
        client,
        folders=["Garage Tapes"],
        album={"albumartist": "Made-up Band", "year": "2019", "genre": "Rock"},
        tracks={"01 intro.mp3": {"title": "Intro"}, "02 untitled.flac": {"title": "Bus Stop"}},
        rename=True,
    )
    assert status == 202
    found = proposal(client, "Garage Tapes")
    assert found is not None and found["state"] == "edited"
    chosen = found["chosen"]
    assert chosen["release"] is None and chosen["by_hand"] == [
        "albumartist",
        "genre",
        "title",
        "year",
    ]
    first = chosen["changes"][0]
    assert {t["field"]: (t["from"], t["to"]) for t in first["tags"]} == {
        "title": (None, "Intro"),
        "albumartist": (None, "Made-up Band"),
        "year": (None, 2019),
        "genre": (None, "Rock"),
    }
    assert first["path"] == {
        "from": "Garage Tapes/01 intro.mp3",
        "to": "Made-up Band/2019 - Garage Tapes/01 Intro.mp3",
    }
    # Nothing was written yet.
    assert {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in (music / "Garage Tapes").iterdir()
        if p.is_file()
    } == before
    listed = await (await client.get("/api/libraries/1/proposals")).json()
    assert listed["counts"]["edited"] == 1
    applied = await client.post(f"/api/proposals/{found['id']}/apply", json={})
    assert applied.status == 202
    await idle(client)
    new = music / "Made-up Band" / "2019 - Garage Tapes"
    assert tags(new / "02 Bus Stop.flac") == {
        "title": "Bus Stop",
        "album": "Garage Tapes",
        "albumartist": "Made-up Band",
        "year": 2019,
        "track": 2,
    }
    # The scans folder went with the album, as a match's extras do.
    assert (new / "Scans" / "front.png").is_file()
    done = proposal(client, "Made-up Band/2019 - Garage Tapes")
    assert done is not None and done["state"] == "applied"
    assert done["detail"]["hand"] == ["albumartist", "genre", "title", "year"]
    job = done["detail"]["applied_by"]
    assert (await client.post(f"/api/jobs/{job}/undo", json={})).status == 202
    await idle(client)
    assert {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in (music / "Garage Tapes").iterdir()
        if p.is_file()
    } == before
    # Nothing waits to be written again (decision 0082): it had no proposal before its edit.
    assert proposal(client, "Garage Tapes") is None


async def test_an_edit_alone_renames_nothing(client: Client, tmp_path: Path) -> None:
    """Decision 0079: names follow the library's only through Rename, so an edit of what
    they are made from changes the tags and leaves every file where it is."""
    status, _data = await edit(
        client,
        folders=["Garage Tapes"],
        album={"albumartist": "Made-up Band", "year": "2019"},
        tracks={"01 intro.mp3": {"title": "Intro"}},
    )
    assert status == 202
    found = proposal(client, "Garage Tapes")
    assert found is not None and found["state"] == "edited"
    assert all(c["path"] is None for c in found["chosen"]["changes"])
    assert (await client.post(f"/api/proposals/{found['id']}/apply", json={})).status == 202
    await idle(client)
    assert tags(tmp_path / "music" / "Garage Tapes" / "01 intro.mp3")["title"] == "Intro"


async def test_an_edit_goes_on_top_of_a_match_waiting_in_the_preview(client: Client) -> None:
    service = client.app[MATCH_KEY]
    chosen = {
        "release": "rel-1",
        "changes": [
            {
                "file": "01 intro.mp3",
                "tags": [{"field": "title", "from": None, "to": "Opening"}],
                "path": None,
            },
            {"file": "02 untitled.flac", "tags": [], "path": None},
        ],
        "cover": {"url": "https://example.invalid/front.jpg", "thumbnail": ""},
    }
    service.proposals.keep(1, "Garage Tapes", "sure", [{"release": "rel-1"}], chosen, {}, None)
    await edit(client, folders=["Garage Tapes"], album={"genre": "Rock"})
    found = proposal(client, "Garage Tapes")
    assert found is not None and found["state"] == "edited"
    first = found["chosen"]["changes"][0]
    assert {t["field"]: t["to"] for t in first["tags"]} == {"title": "Opening", "genre": "Rock"}
    # A genre is no part of the names, and the match renames nothing: no file moves.
    assert all(c["path"] is None for c in found["chosen"]["changes"])
    assert found["chosen"]["release"] == "rel-1"
    assert found["chosen"]["cover"] == chosen["cover"]
    # Taken back, the match waits as it did.
    back = await client.post(f"/api/proposals/{found['id']}/unedit", json={})
    assert back.status == 200
    found = proposal(client, "Garage Tapes")
    assert found is not None and (found["state"], found["chosen"]) == ("sure", chosen)


@pytest.mark.parametrize(
    ("body", "error"),
    [
        ({"folders": ["Garage Tapes"], "album": {"colour": "red"}}, "album"),
        ({"folders": ["Garage Tapes"], "album": {"year": "next year"}}, "album"),
        ({"folders": ["Garage Tapes"], "album": {"year": 123456}}, "album"),
        # Shown, never typed (decision 0042): identifiers, loudness and the audio's own.
        ({"folders": ["Garage Tapes"], "album": {"mb_albumid": "x"}}, "album"),
        ({"folders": ["Garage Tapes"], "album": {"rg_album_gain": "-7"}}, "album"),
        ({"folders": ["Garage Tapes"], "album": {"bitrate": "320"}}, "album"),
        ({"folders": ["Garage Tapes"], "album": {"month": 13}}, "album"),
        ({"folders": ["Garage Tapes"], "album": {"comp": "yes"}}, "album"),
        ({"folders": ["Garage Tapes"], "album": {"label": "x" * 1001}}, "album"),
        (
            {"folders": ["Garage Tapes"], "album": {}, "tracks": {"01 intro.mp3": {"bpm": 1000}}},
            "tracks",
        ),
        (
            {
                "folders": ["Garage Tapes"],
                "album": {},
                "tracks": {"01 intro.mp3": {"lyrics": "la " * 7000}},
            },
            "tracks",
        ),
        ({"folders": ["Nowhere"], "album": {"genre": "Rock"}}, "folders"),
        ({"folders": [], "album": {"genre": "Rock"}}, "folders"),
        ({"folders": ["Garage Tapes"], "album": {}}, "nothing"),
        (
            {
                "folders": ["Garage Tapes", "Other"],
                "album": {},
                "tracks": {"01 intro.mp3": {"title": "X"}},
            },
            "together",
        ),
        ({"folders": ["Garage Tapes"], "album": {}, "cover": {"path": "OUTSIDE"}}, "cover"),
        ({"folders": ["Garage Tapes"], "album": {}, "cover": {"upload": "../../x.png"}}, "cover"),
    ],
)
async def test_edits_refused(
    client: Client, tmp_path: Path, body: dict[str, Any], error: str
) -> None:
    if body.get("cover", {}).get("path") == "OUTSIDE":
        body["cover"]["path"] = str(tmp_path / "outside.png")
    status, data = await edit(client, **body)
    assert (status, data) == (422, {"error": error})
    assert proposal(client, "Garage Tapes") is None


async def test_an_edit_that_changes_nothing_leaves_no_trace(client: Client) -> None:
    # Already named the library's way: setting its album to what it is changes nothing.
    status, data = await edit(client, folders=["Band/2020 - Tidy"], album={"album": "Tidy"})
    assert status == 202
    units = client.app[JOBS_KEY].results(data["job"]["id"])
    assert units[0]["result"]["state"] == "not edited"
    assert "Nothing changes" in units[0]["result"]["reason"]
    assert proposal(client, "Band/2020 - Tidy") is None


def test_two_tracks_never_get_one_name(tmp_path: Path) -> None:
    folder = tmp_path / "A"
    folder.mkdir()
    for name in ("x.mp3", "y.mp3"):
        shutil.copyfile(AUDIO / "silence.mp3", folder / name)
    same = {"track": 1, "title": "Same"}
    asked: dict[str, Any] = {
        "root": str(tmp_path),
        "album": {"albumartist": "Band", "album": "A", "year": 2020},
        "tracks": {"x.mp3": same, "y.mp3": same},
        "rename": True,
    }
    result = edit_album("A", asked, None)  # type: ignore[arg-type]
    # Refused, the whole album stayed where it was (rc.29 findings).
    assert result["state"] == "edited"
    assert {c["file"]: c["path"]["to"] for c in result["changes"]} == {
        "x.mp3": "Band/2020 - A/01 Same.mp3",
        "y.mp3": "Band/2020 - A/01 Same (2).mp3",
    }
    # Named so already, nothing moves, whichever comes first.
    there = tmp_path / "Band" / "2020 - A"
    there.mkdir(parents=True)
    for old, new in (("x.mp3", "01 Same (2).mp3"), ("y.mp3", "01 Same.mp3")):
        (folder / old).rename(there / new)
    asked["tracks"] = {"01 Same.mp3": same, "01 Same (2).mp3": same}
    again = edit_album("Band/2020 - A", asked, None)  # type: ignore[arg-type]
    assert [c["path"] for c in again["changes"]] == [None, None]


async def test_several_albums_edited_together(client: Client) -> None:
    status, _data = await edit(
        client, folders=["Garage Tapes", "Other"], album={"genre": "Rock", "year": 2001}
    )
    assert status == 202
    for folder in ("Garage Tapes", "Other"):
        found = proposal(client, folder)
        assert found is not None and found["state"] == "edited"
        assert found["chosen"]["by_hand"] == ["genre", "year"]
    # Their album artists stay as each has them.
    other = proposal(client, "Other")
    assert other is not None
    assert all(t["field"] != "albumartist" for c in other["chosen"]["changes"] for t in c["tags"])


async def test_a_cover_from_the_folders_or_uploaded(client: Client, tmp_path: Path) -> None:
    music = tmp_path / "music"
    scan = music / "Garage Tapes" / "Scans" / "front.png"
    status, _data = await edit(
        client, folders=["Garage Tapes"], album={}, cover={"path": str(scan)}
    )
    assert status == 202
    found = proposal(client, "Garage Tapes")
    assert found is not None and found["chosen"]["cover_path"] == str(scan)
    await client.post(f"/api/proposals/{found['id']}/unedit", json={})
    # It had no proposal before the edit, and has none again.
    assert proposal(client, "Garage Tapes") is None
    image = png(800, 800)
    upload = await client.post("/api/uploads", data=image, headers={"Content-Type": "image/png"})
    assert upload.status == 201
    sent = await answered(upload)
    assert (sent["width"], sent["height"]) == (800, 800)
    shown = await client.get(f"/api/uploads/{sent['upload']}")
    assert (shown.status, await shown.read()) == (200, image)
    assert (
        await client.post(
            "/api/uploads", data=b"not an image", headers={"Content-Type": "image/png"}
        )
    ).status == 415
    await edit(client, folders=["Garage Tapes"], album={}, cover={"upload": sent["upload"]})
    found = proposal(client, "Garage Tapes")
    assert found is not None
    await client.post(f"/api/proposals/{found['id']}/apply", json={})
    await idle(client)
    folder = music / "Garage Tapes"
    assert (folder / "cover.png").read_bytes() == image
    for name in ("01 intro.mp3", "02 untitled.flac"):
        fronts = [i for i in MediaFile(str(folder / name)).images if i.type == ImageType.front]
        assert fronts and fronts[0].data == image
    # Once the undo records are cleared, an upload nothing waits for goes too.
    uploads = tmp_path / "config" / "uploads"
    assert (uploads / sent["upload"]).is_file()
    await client.post("/api/undo/clear", json={})
    assert not (uploads / sent["upload"]).exists()


def test_fields_edited_by_hand_stay_when_matched_again() -> None:
    chosen = {
        "release": "rel",
        "changes": [
            {
                "file": "01 a.mp3",
                "tags": [
                    {"field": "title", "from": "My Title", "to": "Their Title"},
                    {"field": "year", "from": 2019, "to": 2018},
                ],
                "path": {"from": "A/01 a.mp3", "to": "Band/2018 - A/01 Their Title.mp3"},
                "names": {
                    "albumartist": "Band",
                    "album": "A",
                    "year": 2018,
                    "track": 1,
                    "title": "Their Title",
                },
                "credit": {"kind": "MP3"},
            }
        ],
        "cover": None,
    }
    files = [{"name": "01 a.mp3", "tags": {"title": "My Title", "year": 2019}}]
    kept = keep_hand(
        chosen, ["title", "artist"], files, "A", "%albumartist%/%year% - %album%/%track% %title%"
    )
    assert kept is not None
    change = kept["changes"][0]
    assert [t["field"] for t in change["tags"]] == ["year"]
    assert change["path"]["to"] == "Band/2018 - A/01 My Title.mp3"
    assert "credit" not in change
    assert keep_hand(chosen, [], files, "A", "x") is chosen


async def test_a_match_after_an_edit_keeps_what_was_edited(client: Client, tmp_path: Path) -> None:
    await edit(
        client,
        folders=["Garage Tapes"],
        album={"genre": "Rock"},
        tracks={"01 intro.mp3": {"title": "Intro"}},
        rename=True,
    )
    found = proposal(client, "Garage Tapes")
    assert found is not None
    await client.post(f"/api/proposals/{found['id']}/apply", json={})
    await idle(client)
    # The edited title renames it by the library's names; with no album artist, the names
    # take the album's track artist.
    moved = "Made-up Band/Garage Tapes"
    applied = proposal(client, moved)
    assert applied is not None and applied["detail"]["hand"] == ["genre", "title"]
    # A match comes back proposing the release's title and genre, and its year.
    matched = {
        "state": "sure",
        "candidates": [
            {"release": "rel-2", "distance": 0.01, "acoustid": {"files": 0, "agree": 0}}
        ],
        "chosen": {
            "release": "rel-2",
            "changes": [
                {
                    "file": "01 Intro.mp3",
                    "tags": [
                        {"field": "title", "from": "Intro", "to": "Introduction"},
                        {"field": "genre", "from": "Rock", "to": "Punk"},
                        {"field": "year", "from": None, "to": 1999},
                    ],
                    "path": None,
                },
            ],
            "cover": None,
        },
    }
    hooks = match_hooks(client.app[MATCH_KEY])
    assert hooks.record is not None
    hooks.record({"id": 99, "params": {"library": 1}}, moved, "done", matched)
    again = proposal(client, moved)
    assert again is not None and again["detail"]["hand"] == ["genre", "title"]
    fields = [t["field"] for c in again["chosen"]["changes"] for t in c["tags"]]
    assert fields == ["year"]


async def test_every_tag_is_read_from_the_files(client: Client, tmp_path: Path) -> None:
    """Phase 14: every tag the files carry, the audio's own and other programs' tags."""
    folder = tmp_path / "music" / "Garage Tapes"
    flac = MediaFile(str(folder / "02 untitled.flac"))
    flac.label, flac.catalognum, flac.barcode, flac.mb_albumid = "Harbour", "HR-1", "401", "abc"
    flac.rg_track_gain, flac.bpm, flac.initial_key = -7.25, 96, "Am"
    flac.save()
    flac.mgfile.tags["DISCOGS_RELEASE_ID"] = "123456"
    flac.mgfile.save()
    response = await client.get("/api/libraries/1/album/tags", params={"folder": "Garage Tapes"})
    assert response.status == 200
    data = await answered(response)
    assert "label" in data["editable"]["album"] and "lyrics" in data["editable"]["track"]
    assert "mb_albumid" not in data["editable"]["album"] + data["editable"]["track"]
    shown = {f["name"]: f for f in data["files"]}
    second = shown["02 untitled.flac"]
    assert {k: second["tags"].get(k) for k in ("label", "catalognum", "barcode", "mb_albumid")} == {
        "label": "Harbour",
        "catalognum": "HR-1",
        "barcode": "401",
        "mb_albumid": "abc",
    }
    assert (
        second["tags"]["rg_track_gain"],
        second["tags"]["bpm"],
        second["tags"]["initial_key"],
    ) == (
        -7.25,
        96,
        "Am",
    )
    assert second["tags"]["track"] == 2 and "disc" not in second["tags"]
    assert second["audio"]["format"] == "FLAC" and second["audio"]["size"] > 0
    assert second["other"] == {"DISCOGS_RELEASE_ID": "123456"}
    # The MP3's encoder settings (TSSE): a tag mediafile reads but doesn't edit.
    assert set(shown["01 intro.mp3"]["other"]) == {"TSSE"}
    gone = await client.get("/api/libraries/1/album/tags", params={"folder": "Nowhere"})
    assert gone.status == 404


async def test_release_and_track_tags_are_edited_and_written(
    client: Client, tmp_path: Path
) -> None:
    """Phase 14: the release, a track's credits and its key go through the preview and are
    written like any edit; neither renames the album."""
    for name in ("01 intro.mp3", "02 untitled.flac"):
        media = MediaFile(str(tmp_path / "music" / "Garage Tapes" / name))
        media.year = 2012
        media.save()
    status, _ = await edit(
        client,
        folders=["Garage Tapes"],
        album={"label": "Harbour", "catalognum": "HR-1", "month": 5, "day": 4},
        tracks={"02 untitled.flac": {"composer": "A. Example", "bpm": "96", "initial_key": "Am"}},
    )
    assert status == 202
    found = proposal(client, "Garage Tapes")
    assert found is not None and found["state"] == "edited"
    assert all(c["path"] is None for c in found["chosen"]["changes"])
    second = next(c for c in found["chosen"]["changes"] if c["file"] == "02 untitled.flac")
    assert {t["field"]: t["to"] for t in second["tags"]} == {
        "label": "Harbour",
        "catalognum": "HR-1",
        "month": 5,
        "day": 4,
        "composer": "A. Example",
        "bpm": 96,
        "initial_key": "Am",
    }
    assert (await client.post(f"/api/proposals/{found['id']}/apply", json={})).status == 202
    await idle(client)
    media = MediaFile(str(tmp_path / "music" / "Garage Tapes" / "02 untitled.flac"))
    assert (media.label, media.catalognum, media.year, media.month, media.day) == (
        "Harbour",
        "HR-1",
        2012,
        5,
        4,
    )
    assert (media.composer, media.bpm, media.initial_key) == ("A. Example", 96, "Am")
    other = MediaFile(str(tmp_path / "music" / "Garage Tapes" / "01 intro.mp3"))
    assert (other.label, other.composer) == ("Harbour", None)


async def test_a_month_without_a_year_is_refused(client: Client) -> None:
    status, data = await edit(client, folders=["Garage Tapes"], album={"month": 5, "comp": True})
    assert status == 202
    [unit] = client.app[JOBS_KEY].results(data["job"]["id"])
    assert unit["result"] == {
        "state": "not edited",
        "reason": "A release date needs its year as well.",
    }
    assert proposal(client, "Garage Tapes") is None


async def test_new_names_by_the_librarys_names(client: Client) -> None:
    # Look up's "File and folder names" (decision 0055): no field changes, every file named.
    folders = ["Garage Tapes", "Other", "Band/2020 - Tidy"]
    status, data = await edit(client, folders=folders, album={}, rename=True)
    assert status == 202
    states = {
        u["subject"]: u["result"]["state"] for u in client.app[JOBS_KEY].results(data["job"]["id"])
    }
    assert states == {
        "Garage Tapes": "applied",
        "Other": "applied",
        "Band/2020 - Tidy": "already named",
    }
    assert proposal(client, "Other") is None
    renamed = proposal(client, "Someone/Garage Tapes")
    assert renamed is not None and renamed["state"] == "applied"
    paths = sorted(c["path"]["to"] for c in renamed["chosen"]["changes"])
    assert paths == ["Someone/Garage Tapes/01.mp3", "Someone/Garage Tapes/02.flac"]
    assert all(not c["tags"] for c in renamed["chosen"]["changes"])
    # The album named already is left without a trace.
    assert proposal(client, "Band/2020 - Tidy") is None


def test_new_names_are_refused_where_a_name_would_be_empty(tmp_path: Path) -> None:
    folder = tmp_path / "A"
    folder.mkdir()
    shutil.copyfile(AUDIO / "silence.mp3", folder / "x.mp3")
    media = MediaFile(str(folder / "x.mp3"))
    media.title, media.track = "Song", 1
    media.save()
    result = edit_album(
        "A",
        {"root": str(tmp_path), "album": {}, "tracks": {}, "rename": True},
        None,  # type: ignore[arg-type]
    )
    assert result["state"] == "refused"
    assert result["reason"].startswith("x.mp3 has no album artist, year or album,")


def test_an_album_of_several_artists_is_named_into_the_first_ones_folder(
    tmp_path: Path,
) -> None:
    """George, decision 0062: files whose album artist holds several names are filed under
    the first, the file names and tags keeping them all."""
    import mutagen.flac

    folder = tmp_path / "Pier presents Lantern" / "2008 - Harbour"
    folder.mkdir(parents=True)
    shutil.copyfile(AUDIO / "silence.flac", folder / "01 x.flac")
    media = MediaFile(str(folder / "01 x.flac"))
    media.title, media.track, media.album, media.year = "Tide", 1, "Harbour", 2008
    media.save()
    tags = mutagen.flac.FLAC(str(folder / "01 x.flac"))  # type: ignore[no-untyped-call]
    tags["ALBUMARTIST"] = ["Pier", "Lantern"]
    tags.save()
    result = edit_album(
        "Pier presents Lantern/2008 - Harbour",
        {"root": str(tmp_path), "album": {}, "tracks": {}, "rename": True},
        None,  # type: ignore[arg-type]
    )
    assert result["state"] == "edited"
    (change,) = result["changes"]
    assert change["path"]["to"] == "Pier/2008 - Harbour/01 Tide.flac"
    assert not change["tags"]


async def test_moods_and_lyrics_typed_in_edit(client: Client, tmp_path: Path) -> None:
    # George's rc.9 findings (decision 0056): moods typed as Edit shows them are written as
    # values of their own; typed lyrics also get a file beside the track, where none is.
    from gexis_curator import several

    here = tmp_path / "music" / "Garage Tapes"
    (here / "02 untitled.txt").write_text("already here\n")
    status, _ = await edit(
        client,
        folders=["Garage Tapes"],
        album={},
        tracks={
            "01 intro.mp3": {
                "mood": "Relaxed; Sad",
                "bpm": "98",
                "initial_key": "Am",
                "lyrics": "[00:01.00] la",
            },
            "02 untitled.flac": {"lyrics": "Plain words"},
        },
    )
    assert status == 202
    found = proposal(client, "Garage Tapes")
    assert found is not None and found["state"] == "edited"
    changes = {c["file"]: c for c in found["chosen"]["changes"]}
    mood = next(t for t in changes["01 intro.mp3"]["tags"] if t["field"] == "mood")
    assert mood["to"] == ["Relaxed", "Sad"]
    assert changes["01 intro.mp3"]["sidecars"] == [{"ext": ".lrc", "text": "[00:01.00] la\n"}]
    assert changes["02 untitled.flac"]["sidecars"] == [{"ext": ".txt", "text": "Plain words\n"}]
    assert (await client.post(f"/api/proposals/{found['id']}/apply", json={})).status == 202
    await idle(client)
    assert several.read(here / "01 intro.mp3")["mood"] == ["Relaxed", "Sad"]
    media = MediaFile(str(here / "01 intro.mp3"))
    assert (media.bpm, media.initial_key) == (98, "Am")
    assert (here / "01 intro.lrc").read_text() == "[00:01.00] la\n"
    # A lyrics file already beside a track is left as it is.
    assert (here / "02 untitled.txt").read_text() == "already here\n"
