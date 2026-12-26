# SPDX-License-Identifier: GPL-3.0-or-later
"""Rename, album by album as people keep them (the review of release candidate 31): a second
version inside the album's folder, an album twice in one, tracks loose in the artist's folder,
the artist's own files, discs with scans each, lists that name the tracks. Each time everything
is there after it, byte for byte, and as it was after Undo; and Library counts no album more."""

import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import test_unread
from mediafile import Image, ImageType, MediaFile
from test_unread import SILENCE, ClientMaker, idle, posted, said, service
from world_for_tests import KINDS, WORLD, ident, picture

from gexis_curator import jobs
from gexis_curator.app import JOBS_KEY
from gexis_curator.library import SERVICE_KEY
from gexis_curator.proposals import MATCH_KEY

RENAME = {"album": {}, "rename": True}


def song(path: Path, title: str, track: int, album: str = "Tide", **more: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(SILENCE / f"silence{path.suffix}", path)
    media = MediaFile(str(path))
    named = {"title": title, "track": track, "album": album, "artist": "Band", "year": 2001}
    for field, value in {**named, "albumartist": "Band", **more}.items():
        setattr(media, field, value)
    media.save()


def album(folder: Path, release: str | None, kind: str = "mp3", n: int = 2, **more: Any) -> None:
    for i in range(1, n + 1):
        song(folder / f"{i:02d} Song {i}.{kind}", f"Song {i}", i, mb_albumid=release, **more)


def tree(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def names(root: Path) -> list[str]:
    return sorted(tree(root))


Lib = tuple[Any, Path]


async def library(aiohttp_client: ClientMaker, tmp_path: Path, build: Callable[[Path], Any]) -> Lib:
    old = tmp_path / "share" / "old"
    build(old)
    return await service(aiohttp_client, tmp_path, "inplace"), old


async def rename(client: Any, *folders: str) -> dict[str, Any]:
    """The job, once it has ended."""
    asked = {"folders": list(folders), **RENAME}
    status, out = await posted(client, "/api/libraries/1/edit", asked)
    assert status == 202, out
    return dict(out["job"])


async def undone(client: Any, job: dict[str, Any], folder: str | None = None) -> None:
    body = {"folder": folder} if folder is not None else {}
    status, out = await posted(client, f"/api/jobs/{job['id']}/undo", body)
    assert status == 202, out
    units = (await said(client, f"/api/jobs/{out['job']['id']}/units"))["units"]
    assert {u["result"]["state"] for u in units} == {"undone"}, units


# ── A second version inside the album's folder ─────────────────────────────────────────


@pytest.mark.parametrize("release", ["rel-1", "rel-2", None])
@pytest.mark.parametrize("both", [False, True])
async def test_a_second_version_inside_gets_a_folder_beside_it(
    aiohttp_client: ClientMaker, tmp_path: Path, release: str | None, both: bool
) -> None:
    def build(old: Path) -> None:
        album(old / "Band/2001 - Tide", "rel-1", "flac")
        album(old / "Band/2001 - Tide/MP3", release)
        (old / "Band/2001 - Tide/MP3/rip.log").write_text("of the MP3s")

    client, old = await library(aiohttp_client, tmp_path, build)
    before = tree(old)
    inner = "Band/2001 - Tide/MP3"
    # Asked for first, it doesn't get the album's own folder either.
    job = await rename(client, inner, *(["Band/2001 - Tide"] if both else []))
    assert names(old) == [
        "Band/2001 - Tide (MP3)/01 Song 1.mp3",
        "Band/2001 - Tide (MP3)/02 Song 2.mp3",
        "Band/2001 - Tide (MP3)/rip.log",
        "Band/2001 - Tide/01 Song 1.flac",
        "Band/2001 - Tide/02 Song 2.flac",
    ]
    await undone(client, job)
    assert tree(old) == before


async def test_a_version_inside_an_album_that_is_renamed_too(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    def build(old: Path) -> None:
        album(old / "tide rip", "rel-1", "flac")
        album(old / "tide rip/vinyl", "rel-1", "flac")

    client, old = await library(aiohttp_client, tmp_path, build)
    before = tree(old)
    job = await rename(client, "tide rip/vinyl", "tide rip")
    assert {Path(n).parent.name for n in names(old)} == {"2001 - Tide", "2001 - Tide (2)"}
    await undone(client, job)
    assert tree(old) == before


@pytest.mark.parametrize("what", [{"album": "Ebb"}, {"year": 2002}])
async def test_a_version_inside_that_has_another_name_gets_that(
    aiohttp_client: ClientMaker, tmp_path: Path, what: dict[str, Any]
) -> None:
    """Of the same release, but its names ask for a folder of its own: nothing is there."""

    def build(old: Path) -> None:
        album(old / "Band/2001 - Tide", "rel-1", "flac")
        album(old / "Band/2001 - Tide/MP3", "rel-1", **what)

    client, old = await library(aiohttp_client, tmp_path, build)
    inner = "Band/2001 - Tide/MP3"
    named = "Band/2001 - Ebb" if "album" in what else "Band/2002 - Tide"
    row = (await rows(client))[inner]
    assert (row["to"], row["beside"]) == (named, False)
    await rename(client, inner)
    assert {str(Path(n).parent) for n in names(old)} == {"Band/2001 - Tide", named}
    assert not any(row["rename"] for row in (await rows(client)).values())


@pytest.mark.parametrize("tagged", [True, False])
async def test_a_disc_inside_still_joins_its_album(
    aiohttp_client: ClientMaker, tmp_path: Path, tagged: bool
) -> None:
    def build(old: Path) -> None:
        one: dict[str, Any] = {"disc": 1, "disctotal": 2} if tagged else {}
        two: dict[str, Any] = {"disc": 2, "disctotal": 2} if tagged else {}
        album(old / "Band/2001 - Tide", "rel-1", **one)
        for i in (1, 2):
            path = old / f"Band/2001 - Tide/CD2/0{i} Other {i}.mp3"
            song(path, f"Other {i}", i, mb_albumid="rel-1", **two)

    client, old = await library(aiohttp_client, tmp_path, build)
    before = tree(old)
    job = await rename(client, "Band/2001 - Tide/CD2")
    assert {Path(n).parent.as_posix() for n in names(old)} == {"Band/2001 - Tide"}
    await undone(client, job)
    assert tree(old) == before
    await idle(client)


# ── What goes along, and what stays with the artist ────────────────────────────────────


def artists_own(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "artist.jpg").write_bytes(b"the artist")
    (folder / "biography.txt").write_text("born, sang")


async def came(client: Any, job: dict[str, Any]) -> dict[str, Any]:
    return await said(client, f"/api/jobs/{job['id']}/came")


async def test_tracks_loose_in_the_artists_folder_leave_it_with_its_own(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    def build(old: Path) -> None:
        artists_own(old / "Band")
        (old / "Band/folder.jpg").write_bytes(b"whose")
        (old / "Band/cover.jpg").write_bytes(b"of the loose one")
        (old / "Band/Scans").mkdir()
        (old / "Band/Scans/1.jpg").write_bytes(b"scan")
        album(old / "Band", "rel-1")
        (old / "Band/01 Song 1.lrc").write_text("[00:01.00] la")
        album(old / "Band/2005 - Other", "rel-2", album="Other", year=2005)
        for name in ("1999 - Dusk (SACD)/01 Dusk.dff", "2010 - Live/01 Live.dts", "Film/a.mkv"):
            (old / "Band" / name).parent.mkdir()
            (old / "Band" / name).write_bytes(bytes(5000))

    client, old = await library(aiohttp_client, tmp_path, build)
    before = tree(old)
    job = await rename(client, "Band")
    moved = {"01 Song 1.mp3", "02 Song 2.mp3", "01 Song 1.lrc", "cover.jpg"}
    expected = {
        f"Band/2001 - Tide/{n}" if (n := k.removeprefix("Band/")) in moved else k for k in before
    }
    assert set(names(old)) == expected
    assert (await came(client, job))["stayed"] == {"files": 4, "artists": 0}
    await undone(client, job)
    assert tree(old) == before


@pytest.mark.parametrize("own", ["2001 - Tide old", "Rips"])
async def test_an_album_with_another_inside_keeps_its_scans_in_a_folder_of_its_own(
    aiohttp_client: ClientMaker, tmp_path: Path, own: str
) -> None:
    def build(old: Path) -> None:
        album(old / own, "rel-1", "flac")
        album(old / own / "MP3", "rel-1")
        (old / own / "Scans").mkdir()
        (old / own / "Scans/1.jpg").write_bytes(b"scan")
        (old / own / "rip.log").write_text("log")

    client, old = await library(aiohttp_client, tmp_path, build)
    before = tree(old)
    job = await rename(client, own)
    there = {n for n in names(old) if n.startswith("Band/2001 - Tide/")}
    with_it = {"Band/2001 - Tide/Scans/1.jpg", "Band/2001 - Tide/rip.log"}
    assert there & with_it == (with_it if own != "Rips" else set())
    await undone(client, job)
    assert tree(old) == before


@pytest.mark.parametrize("old_name", ["the band", "Band, The", "Zoe\u0301"])
@pytest.mark.parametrize("runs", ["one", "each"])
async def test_the_artists_files_go_with_the_last_of_its_albums(
    aiohttp_client: ClientMaker, tmp_path: Path, old_name: str, runs: str
) -> None:
    artist = "Zo\u00e9" if old_name.startswith("Zoe") else "The Band"
    more: dict[str, Any] = {"albumartist": artist, "artist": artist}

    def build(old: Path) -> None:
        artists_own(old / old_name)
        (old / old_name / "extrafanart").mkdir()
        (old / old_name / "extrafanart/1.jpg").write_bytes(b"live")
        (old / old_name / ".DS_Store").write_bytes(b"a system's")
        album(old / old_name, "rel-0", album="Early", **more)
        for n in (1, 2):
            album(old / old_name / f"Album {n}", f"rel-{n}", album=f"Album {n}", **more)

    client, old = await library(aiohttp_client, tmp_path, build)
    before = tree(old)
    each = [f"{old_name}/Album 1", old_name, f"{old_name}/Album 2"]
    jobs = (
        [await rename(client, *each)] if runs == "one" else [await rename(client, f) for f in each]
    )
    assert {n.split("/")[0] for n in names(old)} == {artist}
    top = {n for n in names(old) if n.count("/") == 1}
    assert top == {f"{artist}/{n}" for n in ("artist.jpg", "biography.txt", ".DS_Store")}
    assert (old / artist / "extrafanart/1.jpg").is_file() and not (old / old_name).exists()
    for job in reversed(jobs):
        await undone(client, job)
    assert tree(old) == before


@pytest.mark.parametrize("first", ["Ebb", "Tide"])
async def test_a_rename_undone_under_one_that_took_the_artists_files_further(
    aiohttp_client: ClientMaker, tmp_path: Path, first: str
) -> None:
    """Which album had them with it isn't the same each time: what is another album's says
    nothing of where this one is."""

    def build(old: Path) -> None:
        artists_own(old / "Band, The")
        for name in ("Ebb", "Tide"):
            album(old / f"Band, The/{name}", f"rel-{name}", album=name)

    client, old = await library(aiohttp_client, tmp_path, build)
    before = tree(old)
    job = await rename(client, "Band, The/Ebb", "Band, The/Tide")  # with Tide
    both = [f"Band/2001 - {name}" for name in ("Ebb", "Tide")]
    body = {"folders": both, "album": {"albumartist": "The Band"}, "write": True}
    assert (await posted(client, "/api/libraries/1/edit", body))[0] == 202
    await rename(client, *reversed(both))  # with Ebb
    assert (old / "The Band/artist.jpg").is_file() and not (old / "Band").exists()
    # The first Rename undone by itself: names that the last one gave stay.
    await undone(client, job, f"Band, The/{first}")
    there = {str(Path(n).parent) for n in names(old)}
    assert there == {"The Band", "The Band/2001 - Ebb", "The Band/2001 - Tide"}
    known = await rows(client)
    assert set(known) == {"The Band/2001 - Ebb", "The Band/2001 - Tide"}
    assert len({row["proposal"] for row in known.values()} - {None}) == 2  # each its own
    for name in ("Ebb", "Tide"):
        at = f"/api/libraries/1/album/changes?folder=The Band/2001 - {name}"
        wrote = [change["what"] for change in (await said(client, at))["changes"]]
        assert wrote == ["rename", "edit", *(["rename"] if name != first else [])], name
    written = [j for j in client.app[JOBS_KEY].all() if j["kind"] == "apply"]
    for each in sorted(written, key=lambda j: -j["id"]):
        await undone(client, each)
    assert set(await rows(client)) == {"Band, The/Ebb", "Band, The/Tide"}
    assert tree(old) == before


async def test_the_artists_files_stay_with_music_the_curator_doesnt_read(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    def build(old: Path) -> None:
        artists_own(old / "Band, The")
        for n in (1, 2):
            album(old / f"Band, The/Album {n}", f"rel-{n}", album=f"Album {n}")
        (old / "Band, The/Dusk (SACD)").mkdir()
        (old / "Band, The/Dusk (SACD)/1.dff").write_bytes(b"FRM8" + bytes(5000))

    client, old = await library(aiohttp_client, tmp_path, build)
    before = tree(old)
    job = await rename(client, "Band, The/Album 1", "Band, The/Album 2")
    stays = {"Band, The/artist.jpg", "Band, The/biography.txt", "Band, The/Dusk (SACD)/1.dff"}
    assert {n for n in names(old) if n.startswith("Band, The/")} == stays
    assert (await came(client, job))["stayed"] == {"files": 2, "artists": 0}
    await undone(client, job)
    assert tree(old) == before


async def test_names_without_an_artist_leave_its_files_and_say_so(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    def build(old: Path) -> None:
        artists_own(old / "Band")
        for n in (1, 2):
            album(old / f"Band/Album {n}", f"rel-{n}", album=f"Album {n}")

    client, old = await library(aiohttp_client, tmp_path, build)
    before = tree(old)
    names_of = {"template": "%albumartist% - %album%/%track% %title%"}
    assert (await posted(client, "/api/profiles/1/template", names_of))[0] == 200
    job = await rename(client, "Band/Album 1", "Band/Album 2")
    tops = {str(Path(n).parent) for n in names(old)}
    assert tops == {"Band", "Band - Album 1", "Band - Album 2"}
    assert (await came(client, job))["stayed"] == {"files": 0, "artists": 2}
    await undone(client, job)
    assert tree(old) == before


async def test_the_second_discs_files_come_along_with_a_number(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    def build(old: Path) -> None:
        for d in (1, 2):
            disc = old / f"Band/Tide/CD{d}"
            album(disc, "rel-1", disc=d, disctotal=2)
            (disc / "Scans").mkdir()
            (disc / "Scans/back.jpg").write_bytes(b"back %d" % d)
            (disc / "cover.jpg").write_bytes(b"the same on both")
            (disc / "rip.log").write_text(f"log {d}")

    client, old = await library(aiohttp_client, tmp_path, build)
    before = tree(old)
    job = await rename(client, "Band/Tide")
    beside = {Path(n).relative_to("Band/2001 - Tide").as_posix() for n in names(old)}
    assert {n for n in beside if not n.endswith(".mp3")} == {
        *("cover.jpg", "cover (2).jpg", "rip.log", "rip (2).log"),
        *("Scans/back.jpg", "Scans (2)/back.jpg"),
    }
    assert not (old / "Band/Tide").exists()
    await undone(client, job)
    assert tree(old) == before


def disc(folder: Path, d: int, cover: str = "cover.jpg") -> None:
    """One disc of an album with everything beside its tracks that discs have."""
    album(folder, "rel-1", disc=d, disctotal=2)
    (folder / "01 Song 1.lrc").write_text(f"[00:01.00] disc {d}")
    (folder / cover).write_bytes(picture(f"disc {d}"))
    (folder / "rip.log").write_text(f"log {d}")
    (folder / "disc.cue").write_text('FILE "01 Song 1.mp3" MP3\nFILE "02 Song 2.mp3" MP3\n')
    (folder / "Scans").mkdir()
    (folder / "Scans/back.jpg").write_bytes(b"back %d" % d)


BESIDE = {
    *("cover.jpg", "cover (2).jpg", "rip.log", "rip (2).log", "disc.cue", "disc (2).cue"),
    *("Scans/back.jpg", "Scans (2)/back.jpg", "1-01 Song 1.lrc", "2-01 Song 1.lrc"),
}


@pytest.mark.parametrize("second", ["cover.jpg", "folder.jpg"])
async def test_the_discs_of_an_album_whose_folder_keeps_its_name_come_up_into_it(
    aiohttp_client: ClientMaker, tmp_path: Path, second: str
) -> None:
    """The usual case: only the discs are joined. Their covers, scans and logs stayed behind, in
    two folders without music."""
    tide = "Band/2001 - Tide"

    def build(old: Path) -> None:
        disc(old / tide / "CD1", 1, "folder.jpg" if second == "cover.jpg" else "cover.jpg")
        disc(old / tide / "CD2", 2, second)
        # What isn't the discs': the album's own booklet, and a folder with other music.
        (old / tide / "booklet.pdf").write_bytes(b"booklet")
        album(old / tide / "CD2/Interview", "rel-9", album="Talk")

    client, old = await library(aiohttp_client, tmp_path, build)
    before = tree(old)
    # The interview is an album of its own to the index: only the discs are joined here.
    job = await rename(client, tide)
    here = {Path(n).relative_to(tide).as_posix() for n in names(old)}
    talk = {f"CD2/Interview/0{i} Song {i}.mp3" for i in (1, 2)}
    first, other = (
        ("folder.jpg", "cover (2).jpg")
        if second == "cover.jpg"
        else ("cover.jpg", "folder (2).jpg")
    )
    tracks = {f"{d}-0{i} Song {i}.mp3" for d in (1, 2) for i in (1, 2)}
    covers = {"cover.jpg", "cover (2).jpg"}
    assert here == (BESIDE - covers) | {first, other, "booklet.pdf"} | tracks | talk
    assert not (old / tide / "CD1").exists()
    assert '"2-01 Song 1.mp3"' in (old / tide / "disc (2).cue").read_text()
    # The first disc's cover is the album's: none is to be looked for.
    row = (await rows(client))[tide]
    assert (row["cover_file"], row["rename"], row["discs"]) == (first, False, 0)
    again = await came(client, await rename(client, tide))
    assert (again["written"], again["without"]) == (0, 1)
    await undone(client, job)
    assert tree(old) == before


async def test_a_disc_inside_brings_its_files_and_leaves_the_albums(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """The first disc lies in the album's folder itself."""
    tide = "Band/2001 - Tide"

    def build(old: Path) -> None:
        disc(old / tide, 1, "folder.jpg")
        disc(old / tide / "CD2", 2)
        for path in (old / tide / "CD2").glob("*.mp3"):
            media = MediaFile(str(path))
            media.images = [Image(picture("in the files"), type=ImageType.front)]
            media.save()

    client, old = await library(aiohttp_client, tmp_path, build)
    before = tree(old)
    job = await rename(client, tide, f"{tide}/CD2")
    here = {Path(n).relative_to(tide).as_posix(): b for n, b in tree(old).items()}
    assert {n for n in here if not n.endswith(".mp3")} == (BESIDE - {"cover.jpg"}) | {"folder.jpg"}
    assert here["folder.jpg"] == picture("disc 1") and here["cover (2).jpg"] == picture("disc 2")
    row = (await rows(client))[tide]
    assert (row["cover_file"], row["rename"]) == ("folder.jpg", False)
    await undone(client, job)
    assert tree(old) == before


async def test_a_disc_inside_without_a_cover_file_leaves_the_albums_cover(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """The cover its tracks carry was saved over the album's own."""
    tide = "Band/2001 - Tide"

    def build(old: Path) -> None:
        disc(old / tide, 1)
        disc(old / tide / "CD2", 2)
        (old / tide / "CD2/cover.jpg").unlink()
        for path in (old / tide / "CD2").glob("*.mp3"):
            media = MediaFile(str(path))
            media.images = [Image(picture("in the files"), type=ImageType.front)]
            media.save()

    client, old = await library(aiohttp_client, tmp_path, build)
    before = tree(old)
    job = await rename(client, tide, f"{tide}/CD2")
    assert (old / tide / "cover.jpg").read_bytes() == picture("disc 1")
    await undone(client, job)
    assert tree(old) == before


@pytest.mark.parametrize("mode", ["inplace", "move"])
async def test_an_album_of_discs_put_back_is_as_it_was_identified(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    """After the next check it was said that its files had changed since, and Use all left it
    out: the index knew the folder the discs are in, and not theirs."""
    old = tmp_path / "share" / "old"
    for d in (1, 2):
        album(old / f"Other/Discs/CD{d}", None, album="Discs", disc=d)
    before = tree(old)
    monkeypatch.setattr(test_unread, "MATCH", "undos_for_tests:of_discs")
    client = await service(aiohttp_client, tmp_path, mode)
    ask = "/api/libraries/1"
    await posted(client, f"{ask}/match", {"folders": ["Other/Discs"]})
    found = client.app[MATCH_KEY].proposals.find(1, "Other/Discs")
    assert found is not None
    use = {"proposals": [found["id"]]}
    assert (await posted(client, f"{ask}/use", use))[0] == 202
    if mode == "inplace":
        await rename(client, "Other/Discs")
    assert not (old / "Other/Discs/CD1").exists()
    changed: list[Any] = []
    client.app[SERVICE_KEY].libraries.noticed = lambda *of: changed.append(of)
    written = [j for j in client.app[JOBS_KEY].all() if j["kind"] == "apply"]
    for job in sorted(written, key=lambda j: -j["id"]):
        await undone(client, job)
        folders = client.app[SERVICE_KEY].libraries.folders(1)
        assert folders == ["Other/Discs/CD1", "Other/Discs/CD2"]  # before any check
    assert (await posted(client, f"{ask}/scan", {}))[0] == 202
    assert changed == [] and tree(old) == before
    [row] = (await said(client, f"{ask}/matches"))["rows"]
    assert (row["folder"], row["state"], row["changed"]) == ("Other/Discs", "sure", 0)


# ── The same into a library, copied or moved ───────────────────────────────────────────


async def into(client: Any, **asked: Any) -> dict[str, Any]:
    """Everything that can go from the old folder, gone; what the job says of it."""
    status, _ = await posted(client, "/api/libraries/1/move", asked)
    assert status == 202
    job = max(j["id"] for j in client.app[JOBS_KEY].all() if j["kind"] == "apply")
    return {"id": job, **await said(client, f"/api/jobs/{job}/units")}


@pytest.mark.parametrize("mode", ["copy", "move"])
async def test_loose_tracks_come_in_without_what_is_the_artists(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str
) -> None:
    old, new = tmp_path / "share/old", tmp_path / "share/new"
    artists_own(old / "Band")
    (old / "Band/cover.jpg").write_bytes(b"of the loose one")
    (old / "Band/tide.m3u").write_text("01 Song 1.mp3\nother.mp3\n")
    for i in (1, 2):
        song(old / f"Band/0{i} Song {i}.mp3", f"New {i}", i, mb_albumid="rel-1")
    (old / "Band/1999 - Dusk (SACD)").mkdir()
    (old / "Band/1999 - Dusk (SACD)/01 Dusk.dff").write_bytes(b"FRM8" + bytes(5000))
    before = tree(old)
    client = await service(aiohttp_client, tmp_path, mode)
    out = await into(client)
    assert names(new) == [
        f"Band/2001 - Tide/{n}" for n in ("01 New 1.mp3", "02 New 2.mp3", "cover.jpg")
    ]
    assert out["stayed"] == {"files": 3, "artists": 0}
    stays = {"Band/artist.jpg", "Band/biography.txt", "Band/1999 - Dusk (SACD)/01 Dusk.dff"}
    assert stays < set(names(old))
    # A list left in the old folder isn't written to, nor any original of a copy.
    assert {n: before[n] for n in names(old)} == tree(old)
    assert mode == "move" or tree(old) == before
    await undone(client, out)
    assert tree(old) == before and names(new) == []


@pytest.mark.parametrize("mode", ["copy", "move"])
async def test_an_artist_comes_in_with_its_own_files_or_they_are_said_to_stay(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str
) -> None:
    old, new = tmp_path / "share/old", tmp_path / "share/new"
    for artist in ("Aldo", "Bea"):
        artists_own(old / artist)
        for n in (1, 2):
            more: dict[str, Any] = {"albumartist": artist, "artist": artist}
            album(old / artist / f"Album {n}", f"rel-{artist}{n}", album=f"Album {n}", **more)
    before = tree(old)
    client = await service(aiohttp_client, tmp_path, mode)
    names_of = {"template": "%albumartist% - %album%/%track% %title%"}
    await posted(client, "/api/profiles/1/template", names_of)
    out = await into(client)
    assert {n.count("/") for n in names(new)} == {1}  # nothing in the library's own folder
    assert out["stayed"] == {"files": 0, "artists": 4}
    assert sum(n.endswith(("artist.jpg", "biography.txt")) for n in names(old)) == 4
    await undone(client, out)
    assert tree(old) == before and names(new) == []
    await posted(client, "/api/profiles/1/template", {"template": None})
    out = await into(client)
    assert {n for n in names(new) if n.count("/") == 1} == {
        f"{artist}/{name}" for artist in ("Aldo", "Bea") for name in ("artist.jpg", "biography.txt")
    }
    assert out["stayed"] == {"files": 0, "artists": 0}
    assert mode == "copy" or names(old) == []
    await undone(client, out)
    assert tree(old) == before and names(new) == []


@pytest.mark.parametrize("mode", ["inplace", "copy", "move"])
async def test_one_album_twice_in_a_folder_comes_in_as_two(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    old, new = tmp_path / "share/old", tmp_path / "share/new"
    for i in (1, 2):
        for kind in ("mp3", "flac"):
            song(old / f"In/{i}.{kind}", f"In {i}", i, "In")
    (old / "In/cover.jpg").write_bytes(b"cover")
    before = tree(old)
    monkeypatch.setattr(test_unread, "MATCH", "undos_for_tests:twice")
    client = await service(aiohttp_client, tmp_path, mode)
    await posted(client, "/api/libraries/1/match", {"folders": ["In"]})
    found = client.app[MATCH_KEY].proposals.find(1, "In")
    assert found is not None
    asked = {"proposals": [found["id"]]}
    assert (await posted(client, "/api/libraries/1/use", asked))[0] == 202
    if mode == "inplace":
        [row] = (await rows(client)).values()
        assert row["twice"] and row["rename"]
        await rename(client, "In")
        assert not any(row["rename"] for row in (await rows(client)).values())
    assert names(new if mode != "inplace" else old) == [
        "Band/2001 - In (MP3)/01 In 1.mp3",
        "Band/2001 - In (MP3)/02 In 2.mp3",
        "Band/2001 - In/01 In 1.flac",
        "Band/2001 - In/02 In 2.flac",
        "Band/2001 - In/cover.jpg",
    ]
    copies = await said(client, f"/api/libraries/{1 if mode == 'inplace' else 2}/duplicates")
    assert [len(r["copies"]) for r in copies["releases"]] == [2]  # which can offer the MP3s
    written = [j for j in client.app[JOBS_KEY].all() if j["kind"] == "apply"]
    for job in sorted(written, key=lambda j: -j["id"]):
        await undone(client, job)
    assert tree(old) == before and names(new) == []


# ── Cue sheets and playlists ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("folder", ["rips/tide", "Band/2001 - Tide"])
async def test_lists_name_the_files_as_they_are_called_now(
    aiohttp_client: ClientMaker, tmp_path: Path, folder: str
) -> None:
    cue = 'PERFORMER "B\xe4nd"\r\nFILE "tr1.mp3" MP3\r\nFILE "tr2.mp3" MP3\r\n'.encode("cp1252")

    def build(old: Path) -> None:
        for i in (1, 2):
            song(old / folder / f"tr{i}.mp3", f"S\xf6ng {i}", i, mb_albumid="rel-1")
        (old / folder / "tide.cue").write_bytes(cue)
        (old / folder / "tide.m3u").write_text("tr1.mp3\ntr2.mp3\n")

    client, old = await library(aiohttp_client, tmp_path, build)
    before = tree(old)
    job = await rename(client, folder)
    new = old / "Band/2001 - Tide"
    now = cue.replace(b"tr1.mp3", b"01 S\xf6ng 1.mp3").replace(b"tr2.mp3", b"02 S\xf6ng 2.mp3")
    assert (new / "tide.cue").read_bytes() == now
    assert (new / "tide.m3u").read_text() == "01 S\xf6ng 1.mp3\n02 S\xf6ng 2.mp3\n"
    await undone(client, job)
    assert tree(old) == before


# ── A cover for each album of a folder ─────────────────────────────────────────────────


@pytest.mark.parametrize("known", ["both", "one"])
async def test_each_album_of_a_folder_gets_its_own_cover(
    aiohttp_client: ClientMaker,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    known: str,
) -> None:
    ebb, tide = ident("Ebb"), ident("Tide")
    (tmp_path / "world").mkdir()
    world = {"covers": [ebb, tide] if known == "both" else [ebb], "fanart_albums": []}
    (tmp_path / "world/world.json").write_text(json.dumps({**world, "artists": {}, "lyrics": {}}))
    monkeypatch.setenv(WORLD, str(tmp_path / "world"))
    monkeypatch.setitem(jobs.KINDS, "edit", KINDS["edit"])
    monkeypatch.setitem(jobs.KINDS, "apply", KINDS["apply"])

    def build(old: Path) -> None:
        for name, release in (("Ebb", ebb), ("Tide", tide)):
            for i in (1, 2, 3):
                more = {"mb_albumid": release, "mb_releasegroupid": ident(f"{name} group")}
                song(old / f"In/{name[0]}{i}.mp3", f"{name} {i}", i, name, **more)

    client, old = await library(aiohttp_client, tmp_path, build)
    before = tree(old)

    def held(folder: Path) -> dict[str, set[bytes | None]]:
        out: dict[str, set[bytes | None]] = {"E": set(), "T": set()}
        for path in folder.rglob("*.mp3"):
            media = MediaFile(str(path))
            out[media.album[0]].add(media.images[0].data if media.images else None)
        return out

    asked = {"folders": ["In"], "album": {}, "find_cover": True}
    status, out = await posted(client, "/api/libraries/1/edit", asked)
    assert status == 202
    theirs = {picture(tide)} if known == "both" else {None}
    assert held(old) == {"E": {picture(ebb)}, "T": theirs}
    assert not (old / "In/cover.jpg").exists()  # whose would it be?
    [row] = (await said(client, "/api/libraries/1/albums"))["albums"]
    assert row["bare"] is (known == "one")  # the other counts as lacking one still
    # One more run asks only for the one without, and leaves the other's as it is.
    asked_of = tmp_path / "world/asked.txt"
    asked_of.unlink()
    _, again = await posted(client, "/api/libraries/1/edit", asked)
    if known == "one":
        assert ebb not in asked_of.read_text() and tide in asked_of.read_text()
    assert held(old) == {"E": {picture(ebb)}, "T": theirs}
    await undone(client, out["job"])
    assert tree(old) == before and again


# ── What the count of albums to rename goes by ─────────────────────────────────────────

FULL = "%label%/%albumartist%/%original_year% - %album% (%albumtype%, %country%)/%track% %title%"


async def rows(client: Any) -> dict[str, dict[str, Any]]:
    listed = (await said(client, "/api/libraries/1/albums"))["albums"]
    return {row["folder"]: row for row in listed}


def everything(old: Path) -> None:
    """An album of each sort whose names are a matter of their own."""
    more = {"label": "Sea", "original_year": 1999, "albumtype": "album", "country": "DE"}
    named: dict[str, Any] = {"n": 2, **more}
    album(old / "Band/2001 - Right", "rel-r", album="Right", **named)
    album(old / "Band/2001 - One File", "rel-o", album="One File", **named)
    (old / "Band/2001 - One File/01 Song 1.mp3").rename(old / "Band/2001 - One File/wrong.mp3")
    album(old / "x/flac", "rel-1", "flac", **named)
    album(old / "x/mp3", "rel-1", **named)
    album(old / "x/live", "rel-2", albumdisambig="live", **named)
    album(old / "x/again", "rel-1", "flac", **named)
    album(old / "tide rip/ogg", "rel-3", "ogg", album="Inside", **named)
    album(old / "tide rip", "rel-3", "flac", album="Inside", **named)
    long = "\u00e4" * 200
    for i in (1, 2, 3):
        song(old / f"long/{i}.mp3", long, 1, long, mb_albumid="rel-l", **more)
    form = {"albumartist": "Zoe\u0301", "artist": "Zoe\u0301"}
    album(old / "Zoe\u0301/2001 - Two", "rel-z", album="Two", **{**named, **form})
    album(old / "Zo\u00e9/2001 - One", "rel-y", album="One", **{**named, **form})
    for d in (1, 2):
        album(old / f"set/CD{d}", "rel-d", album="Set", disc=d, **named)
    for i, title in ((1, "Star"), (2, None)):
        song(old / f"lacks/{i}.mp3", title or "", i if title else 0, "Lacks", **more)
    for i, year in ((1, 2001), (2, 2002)):
        song(old / f"split/{i}.mp3", f"S{i}", i, "Split", **{**more, "original_year": year})
        MediaFile(str(old / f"split/{i}.mp3"))
    media = MediaFile(str(old / "split/2.mp3"))
    media.year = 2002
    media.save()
    for name, title in (("01 Star.mp3", "Moon"), ("01 Moon.mp3", "Star")):
        song(old / f"Band/2001 - Swap/{name}", title, 1, "Swap", **more)
    (old / "bad").mkdir()
    song(old / "bad/1.mp3", "Fine", 1, "Bad", **more)
    (old / "bad/2.mp3").write_bytes(bytes(3000))
    # The same twice over, each with two files of one name.
    for where in ("y/one", "y/two"):
        for i in (1, 2):
            song(old / f"{where}/{i}.mp3", "Twin", 1, "Twins", mb_albumid="rel-w", **more)
    # One gets the folder another has now, and leaves.
    album(old / "Band/2001 - Later", "rel-a", album="Sooner", **named)
    album(old / "waits", "rel-b", album="Later", **named)


@pytest.mark.parametrize("template", [None, FULL, "%albumartist%/%album%/%artist% - %title%"])
async def test_nothing_is_to_rename_once_everything_was(
    aiohttp_client: ClientMaker, tmp_path: Path, template: str | None
) -> None:
    client, old = await library(aiohttp_client, tmp_path, everything)
    before = tree(old)
    if template:
        await posted(client, "/api/profiles/1/template", {"template": template})
    listed = await rows(client)
    asked = [f for f, row in listed.items() if row["rename"]]
    right = "Band/2001 - Right" if template is None else None
    assert right not in asked and "Band/2001 - One File" in asked
    said_to = {f: listed[f]["to"] for f in asked}
    if template is None:
        assert said_to["x/flac"] == said_to["x/mp3"] == "Band/2001 - Tide"
        assert said_to["Band/2001 - One File"] is None  # its folder's name is right
        assert listed["lacks"]["stays"].startswith("2.mp3 has no track number or title")
    job = await rename(client, *listed)
    left = await rows(client)
    assert [f for f, row in left.items() if row["rename"]] == []
    # What it says it did, and then does nothing more.
    again = await rename(client, *left)
    found = await came(client, again)
    assert found["written"] == 0, found
    assert left["Band/2001 - Tide (MP3)"]["edition"] == "MP3" if template is None else True
    await undone(client, job)
    assert tree(old) == before
    assert {f for f, row in (await rows(client)).items() if row["rename"]} == set(asked)


async def test_what_changes_the_count(aiohttp_client: ClientMaker, tmp_path: Path) -> None:
    def build(old: Path) -> None:
        album(old / "Band/2001 - Tide", "rel-1")

    client, _ = await library(aiohttp_client, tmp_path, build)
    [folder] = await rows(client)
    assert not (await rows(client))[folder]["rename"]
    # A title corrected: the folder's name is right still, and one file's isn't.
    body = {"album": {}, "tracks": {"01 Song 1.mp3": {"title": "New"}}, "write": True}
    assert (await posted(client, "/api/libraries/1/edit", {"folders": [folder], **body}))[0] == 202
    row = (await rows(client))[folder]
    assert row["rename"] and row["to"] is None
    await rename(client, folder)
    assert not (await rows(client))[folder]["rename"]
    # Other names for files alone, and one made of what the index didn't keep.
    for template in (
        "%albumartist%/%year% - %album%/%title%",
        "%albumartist%/%label%%album%/%title%",
    ):
        await posted(client, "/api/profiles/1/template", {"template": template})
        [(folder, row)] = (await rows(client)).items()
        assert row["rename"]
        await rename(client, folder)
        [row] = (await rows(client)).values()
        assert not row["rename"]


async def test_names_made_of_what_wasnt_kept_are_known_after_a_check(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """Files read by an earlier version, and a pattern with the label: they are read once more,
    and only in a library whose names ask for it."""

    def build(old: Path) -> None:
        album(old / "Sea/Tide", "rel-1", label="Sea")
        album(old / "Ebb", "rel-2", album="Ebb", label="Sea")

    client, _ = await library(aiohttp_client, tmp_path, build)
    libraries = client.app[SERVICE_KEY].libraries
    libraries.conn.execute("UPDATE files SET extra = json_remove(extra, '$.naming')")
    libraries.conn.execute("UPDATE folders SET named = json_remove(named, '$.naming')")
    assert libraries.stale(1) == set()
    template = {"template": "%label%/%album%/%track% %title%"}
    await posted(client, "/api/profiles/1/template", template)
    assert libraries.stale(1) == {"Sea/Tide", "Ebb"}
    listed = await rows(client)
    assert {f: (row["rename"], row["to"]) for f, row in listed.items()} == {
        "Sea/Tide": (True, None),  # not known yet
        "Ebb": (True, None),
    }
    await posted(client, "/api/libraries/1/scan", {})
    assert libraries.stale(1) == set()
    listed = await rows(client)
    assert {f: (row["rename"], row["to"]) for f, row in listed.items()} == {
        "Sea/Tide": (False, None),
        "Ebb": (True, "Sea/Ebb"),
    }
