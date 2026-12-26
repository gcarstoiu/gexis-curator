# SPDX-License-Identifier: GPL-3.0-or-later
"""What a Rename, a copy or a move leaves where it is, and says so: a box set's own files, names
that can't be read, a list the curator may not open; and that Library counts no album to rename
once all were, nor a second run finds one."""

import json
import os
from pathlib import Path
from typing import Any

import pytest
import test_unread
from mediafile import MediaFile
from test_rename import (
    album,
    came,
    into,
    library,
    names,
    rename,
    rows,
    song,
    tree,
    undone,
)
from test_unread import ClientMaker, idle, posted, said, service
from world_for_tests import KINDS, WORLD, ident

from gexis_curator import jobs
from gexis_curator.app import JOBS_KEY


def files(folder: Path, *names: str) -> None:
    for name in names:
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(f"{folder.name} {name}".encode())


async def every(client: Any) -> dict[str, Any]:
    """All its albums renamed, as Library's Rename does."""
    return await rename(client, *sorted(await rows(client)))


async def left(client: Any) -> dict[str, Any]:
    return {f: row["to"] for f, row in (await rows(client)).items() if row["rename"]}


async def nothing_more(client: Any, root: Path) -> None:
    """The count is 0, and a second run finds nothing to do."""
    assert await left(client) == {}
    there = names(root)
    job = await every(client)
    units = (await said(client, f"/api/jobs/{job['id']}/units"))["units"]
    done = {u["result"]["state"] for u in units}
    assert done <= {"already named", "not applied", "not edited"}, units
    assert names(root) == there and await left(client) == {}


# ── What isn't the artist's ───────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("mode", "inside"),
    [("inplace", "albums"), ("inplace", "copies"), ("copy", "albums"), ("move", "albums")],
)
async def test_a_box_sets_own_files_dont_become_the_artists(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str, inside: str
) -> None:
    old, new = tmp_path / "share/old", tmp_path / "share/new"
    box = old / "Band/The Box"
    files(box, "folder.jpg", "booklet.pdf", "Scans/1.jpg")
    files(old / "Band", "artist.jpg")
    if inside == "albums":
        album(box / "Tide", "rel-1")
        album(box / "Ebb", "rel-2", album="Ebb")
    else:
        album(box / "FLAC", "rel-1", "flac")
        album(box / "MP3", "rel-1")
    album(old / "Band/2005 - Other", "rel-3", album="Other", year=2005)
    before = tree(old)
    client = await service(aiohttp_client, tmp_path, mode)
    job = await (every(client) if mode == "inplace" else into(client))
    there = names(old if mode == "inplace" else new)
    assert [n for n in there if n.count("/") == 1] == ["Band/artist.jpg"]
    boxes = {f"Band/The Box/{n}" for n in ("folder.jpg", "booklet.pdf", "Scans/1.jpg")}
    # Moved with the last of the artist's albums, from a folder that has the artist's name.
    assert boxes <= set(there if mode == "move" else names(old))
    if mode != "copy":
        stayed = {"files": 3 if mode == "inplace" else 0, "artists": 0}
        assert (await came(client, job))["stayed"] == stayed
    await undone(client, job)
    assert tree(old) == before and (mode == "inplace" or names(new) == [])


async def test_of_folders_inside_each_other_the_outer_one_is_the_artists(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    def build(old: Path) -> None:
        files(old / "band old", "artist.jpg")
        files(old / "band old/Box", "folder.jpg")
        album(old / "band old/Box/Tide", "rel-1")
        album(old / "band old/Box/Ebb", "rel-2", album="Ebb")
        album(old / "band old/Other", "rel-3", album="Other")

    client, old = await library(aiohttp_client, tmp_path, build)
    before = tree(old)
    job = await every(client)
    loose = [n for n in names(old) if not n.endswith(".mp3")]
    assert loose == ["Band/artist.jpg", "band old/Box/folder.jpg"]
    assert (await came(client, job))["stayed"] == {"files": 1, "artists": 0}
    await undone(client, job)
    assert tree(old) == before


@pytest.mark.parametrize("first", ["Tide", "Ebb"])
async def test_a_box_that_went_along_goes_back_whichever_album_is_undone_first(
    aiohttp_client: ClientMaker, tmp_path: Path, first: str
) -> None:
    """The first album undone makes the box's folder again, which the last had taken along."""

    def build(old: Path) -> None:
        files(old / "The Band", "artist.jpg")
        files(old / "The Band/The Box", "folder.jpg", "Scans/1.jpg")
        (old / "The Band/The Box/Empty").mkdir()
        os.utime(old / "The Band/The Box/Empty", (1e9, 1e9))  # not one just made for an album
        album(old / "The Band/The Box/Tide", "rel-1")
        album(old / "The Band/The Box/Ebb", "rel-2", album="Ebb")

    client, old = await library(aiohttp_client, tmp_path, build)
    before = tree(old)
    jobs_of = {t: await rename(client, f"The Band/The Box/{t}") for t in ("Tide", "Ebb")}
    loose = [n for n in names(old) if not n.endswith(".mp3")]
    assert loose == ["Band/The Box/Scans/1.jpg", "Band/The Box/folder.jpg", "Band/artist.jpg"]
    for title in sorted(jobs_of, key=lambda t: t != first):
        await undone(client, jobs_of[title])
    assert tree(old) == before and (old / "The Band/The Box/Empty").is_dir()
    assert not (old / "Band").exists()


@pytest.mark.parametrize("folder", ["The Band", "Band, the", "Downloads"])
async def test_folders_in_the_artists_old_one_go_where_they_are_known_to_be_its(
    aiohttp_client: ClientMaker, tmp_path: Path, folder: str
) -> None:
    theirs = ("artist.jpg", "extrafanart/1.jpg", "Biography/text.html")

    def build(old: Path) -> None:
        files(old / folder, *theirs, "Papers/tax.pdf")
        album(old / folder / "Tide", "rel-1")
        album(old / folder / "Ebb", "rel-2", album="Ebb")

    client, old = await library(aiohttp_client, tmp_path, build)
    before = tree(old)
    job = await every(client)
    assert {f"Band/{n}" for n in theirs} <= set(names(old))
    its_name = folder != "Downloads"
    assert ("Band/Papers/tax.pdf" in names(old)) is its_name
    assert (old / folder).exists() is not its_name
    stayed = {"files": 0 if its_name else 1, "artists": 0}
    assert (await came(client, job))["stayed"] == stayed
    await undone(client, job)
    assert tree(old) == before


async def test_a_file_called_as_an_artists_says_whose_its_folder_is(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """With a single album in it, nothing else does; without one, its files aren't known to be
    anyone's."""

    def build(old: Path) -> None:
        files(old / "bnd", "biography.txt", "folder.jpg")
        album(old / "bnd/Tide", "rel-1")
        files(old / "In", "folder.jpg")
        album(old / "In/Ebb", "rel-2", album="Ebb", albumartist="Bea", artist="Bea")

    client, old = await library(aiohttp_client, tmp_path, build)
    before = tree(old)
    job = await every(client)
    loose = [n for n in names(old) if not n.endswith(".mp3")]
    assert loose == ["Band/biography.txt", "Band/folder.jpg", "In/folder.jpg"]
    await undone(client, job)
    assert tree(old) == before


@pytest.mark.parametrize("others", ["Bea", "Bea, twice"])
async def test_a_folder_of_several_artists_is_none_of_theirs(
    aiohttp_client: ClientMaker, tmp_path: Path, others: str
) -> None:
    """Also once only one artist's albums are left in it, whatever its files are called."""

    def build(old: Path) -> None:
        files(old / "Downloads", "fanart.jpg", "setup.exe")
        album(old / "Downloads/A", "rel-1", album="Aft")
        of: dict[str, Any] = {"albumartist": "Bea", "artist": "Bea"}
        album(old / "Downloads/B", "rel-2", album="Bow", **of)
        if others != "Bea":
            album(old / "Downloads/C", "rel-3", album="Cay", **of)

    client, old = await library(aiohttp_client, tmp_path, build)
    before = tree(old)
    job = await every(client)
    loose = [n for n in names(old) if not n.endswith(".mp3")]
    assert loose == ["Downloads/fanart.jpg", "Downloads/setup.exe"]
    await undone(client, job)
    assert tree(old) == before


@pytest.mark.parametrize("discs", [False, True])
async def test_a_bonus_dvd_makes_an_albums_folder_no_other(
    aiohttp_client: ClientMaker, tmp_path: Path, discs: bool
) -> None:
    beside = ("Scans/1.jpg", "rip.log", "booklet.pdf", "DVD/VIDEO_TS/VTS_01_1.VOB")

    def build(old: Path) -> None:
        for folder, title in (("Tide", "Tide (Deluxe Edition)"), ("bonus", "Ebb")):
            files(old / "Band" / folder, *beside)
            for d in (1, 2) if discs else (0,):
                of: dict[str, Any] = {"disc": d, "disctotal": 2} if d else {}
                at = old / "Band" / folder / (f"CD{d}" if d else "")
                album(at, f"rel-{title}", album=title, **of)

    client, old = await library(aiohttp_client, tmp_path, build)
    before = tree(old)
    job = await every(client)
    for title in ("Tide (Deluxe Edition)", "Ebb"):
        assert {f"Band/2001 - {title}/{n}" for n in beside} <= set(names(old))
    assert not (old / "Band/Tide").exists() and not (old / "Band/bonus").exists()
    await undone(client, job)
    assert tree(old) == before


# ── Names that can't be read, and lists that can't be opened ──────────────────────────


@pytest.mark.parametrize("what", ["a text", "a picture's folder", "an album", "an album's folder"])
async def test_a_name_that_cant_be_read_doesnt_hold_the_artists_last_album(
    aiohttp_client: ClientMaker, tmp_path: Path, what: str
) -> None:
    at = os.fsencode(tmp_path / "share/old/The band")
    odd = {
        "a text": b"/biograf\xeda.txt",
        "a picture's folder": b"/extrafanart/caf\xe9.jpg",
        "an album": b"/Third/caf\xe9.mp3",
        "an album's folder": b"/Troisi\xe8me/x.mp3",
    }[what]

    def build(old: Path) -> None:
        files(old / "The band", "artist.jpg")
        album(old / "The band/Tide", "rel-1")
        album(old / "The band/Ebb", "rel-2", album="Ebb")
        os.makedirs(os.path.dirname(at + odd), exist_ok=True)
        with open(at + odd, "wb") as file:
            file.write((old / "The band/Tide/01 Song 1.mp3").read_bytes())

    def there(old: Path) -> set[bytes]:
        found = os.walk(os.fsencode(old))
        return {
            os.path.relpath(os.path.join(d, n), os.fsencode(old)) for d, _, f in found for n in f
        }

    client, old = await library(aiohttp_client, tmp_path, build)
    before = there(old)
    job = await every(client)
    assert os.path.exists(at + odd)
    music = what.startswith("an album")
    # Beside music it can't list, the artist's other files stay as well.
    assert (old / "Band/artist.jpg").exists() is not music
    assert (await came(client, job))["stayed"] == {"files": 1, "artists": 0}
    assert await left(client) == {}
    await undone(client, job)
    assert there(old) == before


@pytest.mark.skipif(os.geteuid() == 0, reason="the system lets root read everything")
async def test_a_list_that_cant_be_opened_stays_as_it_is_and_is_named(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    def build(old: Path) -> None:
        album(old / "tide rip", "rel-1")
        for name in ("all.m3u", "mine.m3u"):
            (old / "tide rip" / name).write_text("01 Song 1.mp3\n")
        for i in (1, 2):
            path = old / f"tide rip/0{i} Song {i}.mp3"
            path.rename(path.with_name(f"{i}.mp3"))
        (old / "tide rip/all.m3u").write_text("1.mp3\n2.mp3\n")
        (old / "tide rip/mine.m3u").write_text("1.mp3\n")
        (old / "tide rip/all.m3u").chmod(0)

    client, old = await library(aiohttp_client, tmp_path, build)
    job = await every(client)
    [unit] = (await said(client, f"/api/jobs/{job['id']}/units"))["units"]
    assert unit["result"]["state"] == "applied", unit
    assert (unit["result"]["lists"], unit["result"]["unread_lists"]) == (1, ["all.m3u"])
    now = old / "Band/2001 - Tide"
    assert (now / "mine.m3u").read_text() == "01 Song 1.mp3\n"
    await undone(client, job)
    (old / "tide rip/all.m3u").chmod(0o644)
    assert (old / "tide rip/all.m3u").read_text() == "1.mp3\n2.mp3\n"


@pytest.mark.skipif(os.geteuid() == 0, reason="the system lets root write everywhere")
@pytest.mark.parametrize("rights", [0o555, 0])
async def test_another_programs_folder_beside_the_albums_stays(
    aiohttp_client: ClientMaker, tmp_path: Path, rights: int
) -> None:
    """As a media server makes for its pictures of an artist: the last album couldn't be renamed."""

    def build(old: Path) -> None:
        files(old / "The Band", "artist.jpg", "extrafanart/1.jpg", "Texts/In/2.txt")
        album(old / "The Band/Tide", "rel-1")
        (old / "The Band/Texts/In").chmod(rights)
        (old / "The Band/extrafanart").chmod(rights)

    client, old = await library(aiohttp_client, tmp_path, build)
    job = await every(client)
    odd = [old / "The Band/extrafanart", old / "The Band/Texts/In"]
    for folder in odd:
        folder.chmod(0o755)
    assert await left(client) == {}
    loose = [n for n in names(old) if not n.endswith(".mp3")]
    assert loose == ["Band/artist.jpg", "The Band/Texts/In/2.txt", "The Band/extrafanart/1.jpg"]
    if rights:  # else it can't tell how many
        assert (await came(client, job))["stayed"] == {"files": 2, "artists": 0}


async def test_a_list_whose_own_name_cant_be_read_is_passed_over(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    def build(old: Path) -> None:
        album(old / "Band/2001 - Tide", "rel-1")
        for i in (1, 2):
            path = old / f"Band/2001 - Tide/0{i} Song {i}.mp3"
            path.rename(path.with_name(f"{i}.mp3"))
        for name, text in ((b"St\xfccke.m3u", b"1.mp3\n"), (b"\xfc.m3u", b"other.mp3\n")):
            with open(os.fsencode(old / "Band/2001 - Tide") + b"/" + name, "wb") as file:
                file.write(text)

    client, old = await library(aiohttp_client, tmp_path, build)
    job = await every(client)
    [unit] = (await said(client, f"/api/jobs/{job['id']}/units"))["units"]
    assert unit["result"]["state"] == "applied", unit
    # Only the one that names the album's files; as far as its name can be shown.
    assert unit["result"]["unread_lists"] == ["St\ufffdcke.m3u"]
    assert (old / "Band/2001 - Tide/01 Song 1.mp3").exists()
    await nothing_more(client, old)


# ── Whose it is ───────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("mode", ["inplace", "copy", "move"])
async def test_a_folder_with_the_artists_name_goes_before_one_around_it(
    aiohttp_client: ClientMaker, tmp_path: Path, mode: str
) -> None:
    """As in a genre's folder that has no other artist yet."""
    old, new = tmp_path / "share/old", tmp_path / "share/new"
    files(old / "Rock/The Band", "artist.jpg", "biography.txt")
    album(old / "Rock/The Band/Tide", "rel-1")
    album(old / "Rock/The Band/Ebb", "rel-2", album="Ebb")
    album(old / "Rock/Band - Sand", "rel-3", album="Sand")
    before = tree(old)
    client = await service(aiohttp_client, tmp_path, mode)
    job = await (every(client) if mode == "inplace" else into(client))
    there = names(old if mode == "inplace" else new)
    assert {"Band/artist.jpg", "Band/biography.txt"} <= set(there)
    assert (await came(client, job))["stayed"] == {"files": 0, "artists": 0}
    await undone(client, job)
    assert tree(old) == before


async def test_the_last_album_to_leave_is_called_as_the_artist(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """The folder with the artist's name is that album's, and not the artist's."""
    root = tmp_path / "share/old"
    files(root / "The Band Discography", "artist.jpg", "biography.txt")
    album(root / "The Band Discography/Ebb", "rel-2", album="Ebb")
    album(root / "The Band Discography/Sand", "rel-3", album="Sand")
    album(root / "The Band Discography/The Band", "rel-1", album="Band")
    before = tree(root)
    client = await service(aiohttp_client, tmp_path, "inplace")
    job = await every(client)
    assert {"Band/artist.jpg", "Band/biography.txt"} <= set(names(root))
    assert (await came(client, job))["stayed"] == {"files": 0, "artists": 0}
    await undone(client, job)
    assert tree(root) == before


@pytest.mark.parametrize("written", [True, False])
@pytest.mark.parametrize("folder", ["Old", "Old/The Band"])
async def test_an_artists_files_dont_go_to_another_whose_album_left_last(
    aiohttp_client: ClientMaker, tmp_path: Path, folder: str, written: bool
) -> None:
    """Of two albums in the artist's folder one turns out to be another's, once the first left.
    written: before it is renamed, and not together with that."""

    def build(old: Path) -> None:
        files(old / folder, "artist.jpg", "biography.txt")
        album(old / folder / "Tide", "rel-1")
        album(old / folder / "Ebb", "rel-2", album="Ebb")

    client, old = await library(aiohttp_client, tmp_path, build)
    await rename(client, f"{folder}/Tide")
    by = {"folders": [f"{folder}/Ebb"], "album": {"albumartist": "Ann"}, "write": written}
    status, _ = await posted(client, "/api/libraries/1/edit", by)
    assert status == 202
    await idle(client)
    await rename(client, f"{folder}/Ebb")
    loose = [n for n in names(old) if not n.endswith(".mp3")]
    assert "Ann/2001 - Ebb/01 Song 1.mp3" in names(old)
    assert loose == [f"{folder}/artist.jpg", f"{folder}/biography.txt"]


async def test_a_copy_says_that_a_boxs_own_files_stay(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    old = tmp_path / "share/old"
    files(old / "Band", "artist.jpg")
    files(old / "Band/The Box", "booklet.pdf", "Scans/1.jpg")
    for name in ("Tide", "Ebb"):
        album(old / "Band/The Box" / name, f"rel-{name}", album=name)
    album(old / "Band/Sand", "rel-3", album="Sand")
    client = await service(aiohttp_client, tmp_path, "copy")
    job = await into(client)
    assert "Band/artist.jpg" in names(tmp_path / "share/new")
    assert job["stayed"] == {"files": 2, "artists": 0}


@pytest.mark.parametrize("top", ["Tide", "2001 - Tide"])
async def test_an_albums_own_cover_stays_the_albums(
    aiohttp_client: ClientMaker, tmp_path: Path, top: str
) -> None:
    def build(old: Path) -> None:
        for d in (1, 2):
            album(old / f"Band/{top}/CD{d}", "rel-1", disc=d, disctotal=2)
            (old / f"Band/{top}/CD{d}/folder.jpg").write_bytes(b"of disc %d" % d)
        (old / f"Band/{top}/cover.jpg").write_bytes(b"the album's")

    client, old = await library(aiohttp_client, tmp_path, build)
    before = tree(old)
    job = await every(client)
    there = {p.name: p.read_bytes() for p in (old / "Band/2001 - Tide").glob("*.jpg")}
    assert there == {
        "cover.jpg": b"the album's",
        "folder (2).jpg": b"of disc 1",
        "folder (3).jpg": b"of disc 2",
    }
    await undone(client, job)
    assert tree(old) == before


async def test_what_stays_in_a_box_beside_music_no_list_has_is_counted_once(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    def build(old: Path) -> None:
        album(old / "Band/The Box/One", "rel-1")
        files(old / "Band/The Box", "booklet.pdf")
        files(old / "Band/The Box/One", "SACD/a.dff", "SACD/notes.txt", "text.txt")

    client, old = await library(aiohttp_client, tmp_path, build)
    job = await every(client)
    stay = [n for n in names(old) if "The Box" in n and not n.endswith(".dff")]
    assert (await came(client, job))["stayed"] == {"files": len(stay), "artists": 0}, stay


# ── What counts as to rename ──────────────────────────────────────────────────────────


async def test_a_booklets_name_put_right_lets_the_album_be_renamed(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """It isn't the index's to know: the album stays among those to rename."""
    odd = os.fsencode(tmp_path / "share/old/tide rip") + b"/caf\xe9.pdf"

    def build(old: Path) -> None:
        album(old / "tide rip", "rel-1")
        with open(odd, "wb") as file:
            file.write(b"pdf")

    client, old = await library(aiohttp_client, tmp_path, build)
    job = await every(client)
    [unit] = (await said(client, f"/api/jobs/{job['id']}/units"))["units"]
    assert "Rename it first" in unit["result"]["reason"]
    row = (await rows(client))["tide rip"]
    assert (row["rename"], row["stays"]) == (True, None)
    os.rename(odd, odd.replace(b"\xe9", b"e"))
    await every(client)
    assert "Band/2001 - Tide/cafe.pdf" in names(old)
    await nothing_more(client, old)


def extra(old: Path, of: str = "Extra") -> None:
    """Three tracks, and a file on none of them (undos_for_tests.match), whose tags name the
    album or another (of)."""
    album(old / "Extra", None, album="Extra", n=3)
    song(old / "Extra/memo.mp3", "Memo", 7, of)


@pytest.mark.parametrize("kept", [True, False])
async def test_a_file_on_no_track_of_a_used_album(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kept: bool
) -> None:
    """kept: whether what Use left for Rename is; release candidate 31 didn't keep it, and by
    the names of all its files the album would go into two folders."""
    monkeypatch.setattr(test_unread, "MATCH", "undos_for_tests:match")
    client, old = await library(aiohttp_client, tmp_path, lambda old: extra(old, "Notes"))
    conn = client.app[JOBS_KEY].conn
    await used(client, "Extra")
    if not kept:
        conn.execute("UPDATE proposals SET detail = json_remove(detail, '$.for_rename')")
        conn.execute("UPDATE folders SET named = json_remove(named, '$.naming')")
    row = (await rows(client))["Extra"]
    assert (row["rename"], row["stays"]) == (True, None)
    job = await rename(client, "Extra")
    [unit] = (await said(client, f"/api/jobs/{job['id']}/units"))["units"]
    assert unit["result"]["state"] == "applied" and unit["result"]["renamed"] == 3, unit
    assert (old / "Extra/memo.mp3").exists()


async def used(client: Any, folder: str) -> None:
    status, _ = await posted(client, "/api/libraries/1/match", {"folders": [folder]})
    assert status == 202
    await idle(client)
    [row] = (await said(client, "/api/libraries/1/matches"))["rows"]
    status, _ = await posted(client, "/api/libraries/1/use", {"proposals": [row["proposal"]]})
    assert status == 202
    await idle(client)


async def test_a_file_left_over_gets_its_name_once_its_tags_are_given_by_hand(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(test_unread, "MATCH", "undos_for_tests:match")
    client, old = await library(aiohttp_client, tmp_path, extra)
    names_of = {"template": "%album%/%track% %title%"}
    await posted(client, "/api/profiles/1/template", names_of)
    await used(client, "Extra")
    await every(client)
    assert "Extra/memo.mp3" in names(old) and await left(client) == {}
    told = {"title": "Bonus", "track": 9}
    asked = {"folders": ["Extra"], "album": {}, "tracks": {"memo.mp3": told}, "write": True}
    status, out = await posted(client, "/api/libraries/1/edit", asked)
    assert status == 202
    await idle(client)
    assert (await rows(client))["Extra"]["rename"]
    # Undone, it is on no track again; and once more with the tags given.
    by_hand = max(j["id"] for j in client.app[JOBS_KEY].all() if j["kind"] == "apply")
    await undone(client, {"id": by_hand})
    assert out and await left(client) == {}
    await posted(client, "/api/libraries/1/edit", asked)
    await every(client)
    assert "Extra/09 Bonus.mp3" in names(old)
    await nothing_more(client, old)


@pytest.mark.parametrize("outer", ["rip", "can't"])
async def test_a_copy_renamed_before_its_album_leaves_it_the_name(
    aiohttp_client: ClientMaker, tmp_path: Path, outer: str
) -> None:
    """The MP3s from their own page first; then what Library still counts, and all of it. outer:
    the album can be renamed, or has a file without a title, and stays."""

    def build(old: Path) -> None:
        album(old / "tide rip", "rel-1", "flac")
        album(old / "tide rip/MP3", "rel-1")
        if outer == "can't":
            song(old / "tide rip/03.flac", "", 0, mb_albumid="rel-1")

    client, old = await library(aiohttp_client, tmp_path, build)
    before = tree(old)
    first = await rename(client, "tide rip/MP3")
    copy = "Band/2001 - Tide (MP3)"
    assert (await rows(client))[copy]["rename"] is False
    assert (await rows(client))[copy]["edition"] == "MP3"
    jobs_run = [first, *([await every(client)] if outer == "rip" else [])]
    stays = "tide rip" if outer == "can't" else "Band/2001 - Tide"
    assert {str(Path(n).parent) for n in names(old)} == {copy, stays}
    await nothing_more(client, old)
    for job in reversed(jobs_run):
        await undone(client, job)
    assert tree(old) == before


@pytest.mark.parametrize("held", ["by an album", "in a folder inside"])
async def test_an_album_waits_for_the_name_that_another_leaves(
    aiohttp_client: ClientMaker, tmp_path: Path, held: str
) -> None:
    """One of disc folders, which leaves or comes; and a name that only a folder inside it holds."""

    def build(old: Path) -> None:
        for d in (1, 2):
            album(old / f"A/Ebb/CD{d}", "rel-1", album="Ebb", disc=d, disctotal=2)
        at = "Band/2001 - Ebb" if held == "by an album" else "Band/2001 - Ebb/MP3"
        for d in (1, 2) if held == "by an album" else (0,):
            of: dict[str, Any] = {"disc": d, "disctotal": 2} if d else {}
            album(old / at / (f"CD{d}" if d else ""), "rel-2", album="Sand", **of)

    client, old = await library(aiohttp_client, tmp_path, build)
    before = tree(old)
    job = await rename(client, *sorted(await rows(client)))
    assert {Path(n).parent.name for n in names(old)} == {"2001 - Ebb", "2001 - Sand"}
    await undone(client, job)
    assert tree(old) == before


async def test_two_files_of_another_release_dont_make_an_album_two(
    aiohttp_client: ClientMaker, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Rename doesn't part them, so the album gets one cover, in all its files and beside them."""
    tide = ident("Tide")
    (tmp_path / "world").mkdir()
    world = {"covers": [tide], "fanart_albums": [], "artists": {}, "lyrics": {}}
    (tmp_path / "world/world.json").write_text(json.dumps(world))
    monkeypatch.setenv(WORLD, str(tmp_path / "world"))
    monkeypatch.setitem(jobs.KINDS, "edit", KINDS["edit"])
    monkeypatch.setitem(jobs.KINDS, "apply", KINDS["apply"])

    def build(old: Path) -> None:
        for i in range(1, 7):
            of = tide if i < 5 else ident("Other")
            more = {"mb_albumid": of, "mb_releasegroupid": ident(f"{of} group")}
            song(old / f"Band/2001 - Tide/0{i} Song {i}.mp3", f"Song {i}", i, **more)

    client, old = await library(aiohttp_client, tmp_path, build)
    asked = {"folders": ["Band/2001 - Tide"], "album": {}, "find_cover": True}
    status, _ = await posted(client, "/api/libraries/1/edit", asked)
    assert status == 202
    await idle(client)
    assert (old / "Band/2001 - Tide/cover.jpg").exists()
    assert all(MediaFile(str(p)).images for p in old.rglob("*.mp3"))
    [row] = (await rows(client)).values()
    assert not row["bare"] and row["cover_file"] == "cover.jpg"


async def test_what_an_undo_of_put_together_says_of_the_folder_it_went_into(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    """It keeps its own files, and since when they are in the library."""

    def build(old: Path) -> None:
        album(old / "Halves", "rel-1", n=2)
        song(old / "Elsewhere/03 Song 3.mp3", "Song 3", 3, mb_albumid="rel-1")

    client, old = await library(aiohttp_client, tmp_path, build)
    before = tree(old)
    conn = client.app[JOBS_KEY].conn
    long_ago = "2020-01-01T00:00:00+00:00"
    conn.execute("UPDATE folders SET added = ?", (long_ago,))
    asked = {"folders": ["Halves", "Elsewhere"], "into": "Halves"}
    status, _ = await posted(client, "/api/libraries/1/together", asked)
    assert status == 201
    status, _ = await posted(client, "/api/libraries/1/apply", {})
    assert status == 202
    await idle(client)
    assert {Path(n).parent.name for n in names(old)} == {"Halves"}
    job = max(j["id"] for j in client.app[JOBS_KEY].all() if j["kind"] == "apply")
    await undone(client, {"id": job})
    await idle(client)
    assert tree(old) == before
    added = dict(conn.execute("SELECT folder, added FROM folders").fetchall())
    assert added == {"Halves": long_ago, "Elsewhere": long_ago}


async def test_an_album_whose_files_are_to_be_read_once_more_says_so(
    aiohttp_client: ClientMaker, tmp_path: Path
) -> None:
    def build(old: Path) -> None:
        album(old / "Band/2001 - Tide", "rel-1", label="Sea")

    client, _ = await library(aiohttp_client, tmp_path, build)
    conn = client.app[JOBS_KEY].conn
    conn.execute("UPDATE files SET extra = json_remove(extra, '$.naming')")
    conn.execute("UPDATE folders SET named = json_remove(named, '$.naming')")
    names_of = {"template": "%albumartist%/%album% (%label%)/%track% %title%"}
    await posted(client, "/api/profiles/1/template", names_of)
    [row] = (await rows(client)).values()
    assert row["rename"] and row["unsure"]
    await posted(client, "/api/libraries/1/scan", {})
    await idle(client)
    [row] = (await rows(client)).values()
    assert row["rename"] and not row["unsure"] and row["to"] == "Band/Tide (Sea)"
