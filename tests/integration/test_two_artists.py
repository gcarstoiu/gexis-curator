# SPDX-License-Identifier: GPL-3.0-or-later
"""Albums credited to several artists (decision 0080) over HTTP: each artist listed with the
album, looked up by their own MusicBrainz artist, the one shown with the album picked by the
user and written into its folder as artist.jpg and artist.nfo, never over the user's own
file nor while the album waits in Identify, and put back; a biography chosen among those
found."""

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient
from audio_for_tests import make
from mediafile import MediaFile

from gexis_curator import tidying
from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.artists import ARTISTS_KEY, NFO
from gexis_curator.config import Config
from gexis_curator.proposals import MATCH_KEY

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
# The stand-in look-up finds a picture and biographies for artists starting with "a".
ROOF = "a1111111-0000-0000-0000-000000000000"
KITE = "a2222222-0000-0000-0000-000000000000"
RELEASE = "r3333333-0000-0000-0000-000000000000"
DUETS = "Tin Roof/2019 - Duets"


async def never_breached(_password: str) -> bool:
    return False


async def idle(client: Client) -> None:
    for _ in range(400):
        if not client.app[JOBS_KEY].runnable():
            return
        await asyncio.sleep(0.05)
    raise TimeoutError


@pytest.fixture
async def client(aiohttp_client: ClientMaker, tmp_path: Path) -> Client:
    music = tmp_path / "music"
    make(
        music / "Tin Roof" / "2017 - Alone" / "01.mp3",
        title="t",
        album="Alone",
        albumartist="Tin Roof",
        mb_albumartistid=ROOF,
    )
    for n in (1, 2):
        make(
            music / DUETS / f"0{n}.mp3",
            title=f"t{n}",
            album="Duets",
            albumartist="Tin Roof & Kite Season",
            albumartists=["Tin Roof", "Kite Season"],
            mb_albumartistids=[ROOF, KITE],
            mb_albumid=RELEASE,
        )
    (tmp_path / "config").mkdir()
    config = Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=(music,))
    kinds = {"artists": "kinds_for_tests:fake_artist"}
    client = await aiohttp_client(
        create_app(config, cost=Scrypt(n=2**10), breach_check=never_breached, kinds=kinds)
    )
    password = "a fairly long test passphrase"
    await client.post("/api/setup", json={"password": password, "again": password})
    body = {"folder": str(music), "mode": "inplace", "copy_to": None, "players": ["lyrion"]}
    await client.post("/api/libraries", json=body)
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    return client


async def shown(client: Client) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    data = await (await client.get("/api/libraries/1/artists")).json()
    return {a["mbid"]: a for a in data["artists"]}, data["albums"]


async def test_each_artist_is_listed_looked_up_and_shown_as_picked(
    client: Client, tmp_path: Path
) -> None:
    duets = tmp_path / "music" / DUETS
    artists, albums = await shown(client)
    # Filed under the first credited artist (0062), listed under each.
    assert artists[ROOF]["folder"] == "Tin Roof" and artists[ROOF]["shared"] == [DUETS]
    assert artists[KITE]["folder"] is None and artists[KITE]["albums"] == [DUETS]
    assert artists[KITE]["name"] == "Kite Season"
    assert albums[DUETS]["credits"] == [
        {"mbid": ROOF, "name": "Tin Roof"},
        {"mbid": KITE, "name": "Kite Season"},
    ]
    assert albums[DUETS]["shown"] == ROOF and not albums[DUETS]["picked"]

    # Both are looked up. Kite Season, with no folder and no album shown with it, is kept in
    # the curator. Tin Roof's folder is written, and the album shown with it: no folder.jpg
    # there.
    (duets / "folder.jpg").write_bytes(b"the album's own cover")
    await client.post("/api/libraries/1/artists/look-up", json={})
    await idle(client)
    artists, _ = await shown(client)
    assert artists[ROOF]["state"] == "written" and artists[ROOF]["detail"]["waiting"] == []
    assert artists[KITE]["state"] == "kept" and artists[KITE]["detail"]["waiting"] == []
    # The biographies come with the artist asked for on its own.
    one = await client.get("/api/libraries/1/artists/one", params={"mbid": KITE})
    bios = (await one.json())["artist"]["detail"]["bios"]
    assert [b["source"] for b in bios] == ["Wikipedia", "TheAudioDB"]
    assert (tmp_path / "music" / "Tin Roof" / "folder.jpg").is_file()
    assert (duets / "artist.jpg").read_bytes() == b"\xff\xd8\xff\xe0 picture"
    assert (
        f"<musicBrainzArtistID>{ROOF}</musicBrainzArtistID>" in (duets / "artist.nfo").read_text()
    )
    assert (duets / "folder.jpg").read_bytes() == b"the album's own cover"
    _, albums = await shown(client)
    assert {(w["name"], w["mbid"]) for w in albums[DUETS]["written"]} == {
        ("artist.jpg", ROOF),
        ("artist.nfo", ROOF),
    }

    # Kite Season picked: its picture and biography take Tin Roof's place in the album.
    picked = await client.post(
        "/api/libraries/1/album/artist", json={"folder": DUETS, "mbid": KITE}
    )
    assert (await picked.json())["found"] is True
    await idle(client)
    assert (
        f"<musicBrainzArtistID>{KITE}</musicBrainzArtistID>" in (duets / "artist.nfo").read_text()
    )
    artists, albums = await shown(client)
    assert albums[DUETS]["shown"] == KITE and albums[DUETS]["picked"]
    assert {(w["name"], w["mbid"]) for w in albums[DUETS]["written"]} == {
        ("artist.jpg", KITE),
        ("artist.nfo", KITE),
    }
    assert artists[KITE]["shown"] == [DUETS] and artists[ROOF]["shown"] == []

    # Another of its biographies chosen: written again where it was written.
    chose = await client.post(
        "/api/libraries/1/artists/bio", json={"mbid": KITE, "source": "TheAudioDB"}
    )
    assert chose.status == 202
    await idle(client)
    assert "Another made-up life." in (duets / "artist.nfo").read_text()
    missing = await client.post(
        "/api/libraries/1/artists/bio", json={"mbid": KITE, "source": "Nowhere"}
    )
    assert missing.status == 404

    # Put back: what was written for Kite Season into the album goes, the user's own stays.
    back = await client.post(
        "/api/libraries/1/artists/put-back", json={"artists": [artists[KITE]["id"]]}
    )
    assert back.status == 202
    await idle(client)
    assert not (duets / "artist.jpg").exists() and not (duets / "artist.nfo").exists()
    assert (duets / "folder.jpg").read_bytes() == b"the album's own cover"
    _, albums = await shown(client)
    assert albums[DUETS]["written"] == []


async def test_an_album_artist_is_picked_only_among_those_credited(client: Client) -> None:
    other = "a9999999-0000-0000-0000-000000000000"
    refused = await client.post(
        "/api/libraries/1/album/artist", json={"folder": DUETS, "mbid": other}
    )
    assert refused.status == 404
    alone = await client.post(
        "/api/libraries/1/album/artist", json={"folder": "Tin Roof/2017 - Alone", "mbid": ROOF}
    )
    assert alone.status == 404
    # Nothing looked up yet: picked, with nothing to write.
    picked = await client.post(
        "/api/libraries/1/album/artist", json={"folder": DUETS, "mbid": KITE}
    )
    assert await picked.json() == {"job": None, "found": False}


async def test_an_album_waiting_in_identify_is_not_written_into(
    client: Client, tmp_path: Path
) -> None:
    duets = tmp_path / "music" / DUETS
    proposals = client.app[MATCH_KEY].proposals
    # Identified again, it waits in Identify: Library doesn't act on it (decision 0079).
    proposals.keep(1, DUETS, "review", [], None, {}, None)
    artists, albums = await shown(client)
    assert artists[ROOF]["shown"] == [] and not albums[DUETS]["in_library"]
    await client.post("/api/libraries/1/artists/look-up", json={})
    await idle(client)
    assert (tmp_path / "music" / "Tin Roof" / "folder.jpg").is_file()
    assert not (duets / "artist.jpg").exists()
    picked = await client.post(
        "/api/libraries/1/album/artist", json={"folder": DUETS, "mbid": KITE}
    )
    assert await picked.json() == {"job": None, "found": True}

    # Back in Library, it is written; in Identify again, Put back still removes it.
    found = proposals.find(1, DUETS)
    assert found is not None
    proposals.forget(found["id"])
    picked = await client.post(
        "/api/libraries/1/album/artist", json={"folder": DUETS, "mbid": ROOF}
    )
    assert (await picked.json())["job"] is not None
    await idle(client)
    assert (duets / "artist.jpg").is_file()
    proposals.keep(1, DUETS, "review", [], None, {}, None)
    artists, _ = await shown(client)
    assert artists[ROOF]["wrote"] == [DUETS]
    await client.post("/api/libraries/1/artists/put-back", json={"artists": [artists[ROOF]["id"]]})
    await idle(client)
    assert not (duets / "artist.jpg").exists() and not (duets / "artist.nfo").exists()


async def test_the_users_own_file_in_the_album_is_never_replaced(
    client: Client, tmp_path: Path
) -> None:
    duets = tmp_path / "music" / DUETS
    (duets / "artist.jpg").write_bytes(b"the user's own")
    await client.post("/api/libraries/1/artists/look-up", json={})
    await idle(client)
    assert (duets / "artist.jpg").read_bytes() == b"the user's own"
    _, albums = await shown(client)
    assert [w["name"] for w in albums[DUETS]["written"]] == ["artist.nfo"]


async def test_one_name_for_an_artist_written_in_two_ways(client: Client, tmp_path: Path) -> None:
    """rc.30 findings: one MusicBrainz artist, whose albums write the name with one apostrophe
    or another, was two artists on Library."""
    curly, straight = "Kite\u2019s Season", "Kite's Season"
    music = tmp_path / "music"
    for n, name in enumerate((curly, curly, straight), 1):
        make(
            music / "Kites" / f"200{n} - Kites {n}" / "01.mp3",
            title="t",
            album=f"Kites {n}",
            artist=name,
            albumartist=name,
            mb_albumartistid="a4444444-0000-0000-0000-000000000000",
        )
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    mbid = "a4444444-0000-0000-0000-000000000000"
    artists, _ = await shown(client)
    who = artists[mbid]
    assert (who["name"], len(who["albums"])) == (curly, 3)
    assert [(w["name"], w["albums"], w["apart"]) for w in who["ways"]] == [
        (curly, 2, ""),
        (straight, 1, "the apostrophe"),
    ]
    assert "ways" not in artists[ROOF]
    report = (await (await client.get("/api/libraries/1/report")).json())["report"]
    [section] = [s for s in report["sections"] if s["section"] == "names"]
    assert [(f["title"], f["artist"]) for f in section["findings"]] == [(curly, mbid)]
    # Another artist's name, or one of no album, isn't one to write.
    refused = await client.post(
        "/api/libraries/1/artists/name", json={"mbid": mbid, "name": "Someone"}
    )
    assert refused.status == 422
    response = await client.post(
        "/api/libraries/1/artists/name", json={"mbid": mbid, "name": curly}
    )
    job = (await response.json())["job"]
    assert response.status == 202 and job["name"]["act"] == "Write one name for an artist in"
    assert job["units"]["total"] == 1
    await idle(client)
    third = music / "Kites" / "2003 - Kites 3" / "01.mp3"
    media = MediaFile(str(third))
    assert (media.artist, media.albumartist, media.album) == (curly, curly, "Kites 3")
    artists, _ = await shown(client)
    assert "ways" not in artists[mbid] and len(artists[mbid]["albums"]) == 3
    # The album's Changes name it, and Undo puts the old name back.
    where = {"folder": "Kites/2003 - Kites 3"}
    changes = await (await client.get("/api/libraries/1/album/changes", params=where)).json()
    assert [c["what"] for c in changes["changes"]] == ["names"]
    await client.post(f"/api/jobs/{job['id']}/undo", json={})
    await idle(client)
    assert MediaFile(str(third)).albumartist == straight
    again = await client.post("/api/libraries/1/artists/name", json={"mbid": ROOF, "name": "x"})
    assert again.status == 422


async def test_one_name_is_written_as_shown_and_over_no_other_artists(
    client: Client, tmp_path: Path
) -> None:
    mbid, there = "a4444444-0000-0000-0000-000000000000", tmp_path / "music" / "Low Tides"
    ids: dict[str, Any] = {"mb_albumartistid": mbid}
    full, short = "The Low Tides", "Low Tides"
    make(there / "1" / "01.mp3", title="t", album="1", artist=full, albumartist=full, **ids)
    tracks = (full, f"{full} feat. Marram", "Marram & the Red Low Tides", f"{short} & Marram")
    for n, artist in enumerate(tracks, 1):
        make(
            there / "2" / f"0{n}.mp3", title="t", artist=artist, album="2", albumartist=short, **ids
        )
    # Another artist, whose name is this one's and more, as its file's list of artists says.
    kite = f"Kite & {short}"
    more: dict[str, Any] = {"title": "t", "album": "2", "albumartist": short, "artist": kite, **ids}
    make(there / "2" / "05.mp3", artists=[kite], **more)
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    response = await client.post("/api/libraries/1/artists/name", json={"mbid": mbid, "name": full})
    assert response.status == 202
    await idle(client)
    written = [MediaFile(str(there / "2" / f"0{n}.mp3")) for n in range(1, 6)]
    assert [m.artist for m in written] == [*tracks[:3], f"{full} & Marram", kite]
    assert {m.albumartist for m in written} == {full}


@pytest.mark.parametrize("ids", [[ROOF, KITE], [ROOF]])
async def test_an_album_of_two_artists_is_no_spelling_of_the_first(
    client: Client, tmp_path: Path, ids: list[str]
) -> None:
    """Files tagged by another program: both artists in one text, and no list of names."""
    both, music = "Tin Roof & Kite Season", tmp_path / "music"
    of: dict[str, Any] = {"artist": both, "albumartist": both, "mb_albumartistids": ids}
    joint = music / "Tin Roof" / "2020 - Together" / "01.mp3"
    make(joint, title="t", album="Together", **of)
    make(
        music / "Tin Roof" / "2021 - Again" / "01.mp3",
        title="t",
        album="Again",
        artist="Tin roof",
        albumartist="Tin roof",
        mb_albumartistid=ROOF,
    )
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    artists, _ = await shown(client)
    assert artists[ROOF]["name"] == "Tin Roof" and "with_others" not in artists[ROOF]
    assert {w["name"] for w in artists[ROOF]["ways"]} == {"Tin Roof", "Tin roof"}
    assert "Tin Roof/2020 - Together" in artists[ROOF]["albums"]
    report = (await (await client.get("/api/libraries/1/report")).json())["report"]
    [section] = [s for s in report["sections"] if s["section"] == "names"]
    assert [f["message"] for f in section["findings"]] == [
        "on 2 albums · “Tin roof” on 1, apart by capital letters"
    ]
    await client.post("/api/libraries/1/artists/name", json={"mbid": ROOF, "name": "Tin Roof"})
    await idle(client)
    assert (MediaFile(str(joint)).artist, MediaFile(str(joint)).albumartist) == (both, both)
    artists, _ = await shown(client)
    assert "ways" not in artists[ROOF]


async def test_the_report_and_the_page_suggest_one_spelling(client: Client, tmp_path: Path) -> None:
    """MusicBrainz's, though more albums have another."""
    mbid = "a4444444-0000-0000-0000-000000000000"
    for n, name in enumerate(("KITES", "KITES", "Kites"), 1):
        where = tmp_path / "music" / "Kites" / str(n) / "01.mp3"
        make(where, title="t", album=str(n), albumartist=name, mb_albumartistid=mbid)
    client.app[ARTISTS_KEY].artists.keep(1, mbid, "kept", {"facts": {"name": "Kites"}})
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    artists, _ = await shown(client)
    assert [w["name"] for w in artists[mbid]["ways"]] == ["Kites", "KITES"]
    report = (await (await client.get("/api/libraries/1/report")).json())["report"]
    [section] = [s for s in report["sections"] if s["section"] == "names"]
    assert [f["title"] for f in section["findings"]] == ["Kites"]


async def test_what_was_written_is_put_back_wherever_the_artist_is_now(
    client: Client, tmp_path: Path
) -> None:
    """A guest picked as the artist shown with an album is kept in the curator; and an artist's
    folder is no longer its own once another's album is in it."""
    music = tmp_path / "music"
    of: dict[str, Any] = {"title": "t", "albumartist": "Alone", "mb_albumartistid": "a5" + ROOF[2:]}
    make(music / "Rock" / "1" / "01.mp3", album="1", **of)
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    await client.post("/api/libraries/1/artists/look-up", json={})
    await idle(client)
    await client.post("/api/libraries/1/album/artist", json={"folder": DUETS, "mbid": KITE})
    await idle(client)
    more: dict[str, Any] = {"albumartist": "Marram", "mb_albumartistid": "b6" + ROOF[2:]}
    make(music / "Rock" / "2" / "01.mp3", title="t", album="2", **more)
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    artists, _ = await shown(client)
    alone, kite = artists["a5" + ROOF[2:]], artists[KITE]
    assert kite["state"] == "kept" and kite["wrote"] == [DUETS]
    assert alone["folder"] is None and (music / "Rock" / "folder.jpg").is_file()
    (music / "Rock" / "artist.nfo").write_text("changed since")
    ids = [alone["id"], kite["id"]]
    back = await client.post("/api/libraries/1/artists/put-back", json={"artists": ids})
    assert back.status == 202
    await idle(client)
    assert {p.name for p in (music / "Rock").iterdir()} == {"1", "2", "artist.nfo"}
    assert {p.name for p in (music / DUETS).iterdir()} == {"01.mp3", "02.mp3"}
    again = await client.post("/api/libraries/1/artists/put-back", json={"artists": ids})
    assert again.status == 409


async def renamed(client: Client) -> tuple[str, str]:
    """The joint album looked up and renamed: its new folder, and the job's Undo."""
    await client.post("/api/libraries/1/artists/look-up", json={})
    await idle(client)
    body = {"folders": [DUETS], "album": {}, "rename": True}
    job = (await (await client.post("/api/libraries/1/edit", json=body)).json())["job"]["id"]
    await idle(client)
    [new] = (await shown(client))[1]
    assert new != DUETS
    return new, f"/api/jobs/{job}/undo"


async def test_the_curators_files_in_an_album_stay_its_own_after_a_rename_and_its_undo(
    client: Client, tmp_path: Path
) -> None:
    music = tmp_path / "music"
    new, undo = await renamed(client)
    assert [w["name"] for w in (await shown(client))[1][new]["written"]] == ["artist.jpg", NFO]
    await client.post("/api/libraries/1/album/artist", json={"folder": new, "mbid": KITE})
    await idle(client)
    assert KITE in (music / new / NFO).read_text()
    await client.post(undo, json={})
    await idle(client)
    [(back, album)] = (await shown(client))[1].items()
    assert back == DUETS and [w["name"] for w in album["written"]] == ["artist.jpg", NFO]
    await client.post("/api/libraries/1/artists/put-back", json={})
    await idle(client)
    assert {p.name for p in (music / DUETS).iterdir()} == {"01.mp3", "02.mp3"}


async def test_files_written_before_an_earlier_rename_are_known_by_their_content(
    client: Client, tmp_path: Path
) -> None:
    music = tmp_path / "music"
    new, _ = await renamed(client)
    # As a version before this one left it: its record still names the former folder.
    service = client.app[ARTISTS_KEY]
    written = service.artists.albums(1)[RELEASE]["written"]
    service.artists.wrote(1, RELEASE, [{**w, "folder": DUETS} for w in written])
    (music / new / "artist.jpg").write_bytes(b"the user's own by now")
    assert (await shown(client))[1][new]["written"] == []
    await tidying.once(client.app)
    assert [w["name"] for w in (await shown(client))[1][new]["written"]] == [NFO]
    await tidying.once(client.app)
    await client.post("/api/libraries/1/album/artist", json={"folder": new, "mbid": KITE})
    await idle(client)
    assert KITE in (music / new / NFO).read_text()
    await client.post("/api/libraries/1/artists/put-back", json={})
    await idle(client)
    assert not (music / new / NFO).exists()
    assert (music / new / "artist.jpg").read_bytes() == b"the user's own by now"


async def test_one_name_whatever_the_list_beside_it_says(client: Client, tmp_path: Path) -> None:
    """An album artist that is one of the names to replace, and a list with a third spelling."""
    mbid, music = "a4444444-0000-0000-0000-000000000000", tmp_path / "music" / "Low Tides"
    full = "The Low Tides"
    lists = ([full], ["LOW TIDES"], ["Low Tides", "Marram"], ["Marram"], None)
    for n, names in enumerate(lists):
        name = full if n == 0 else "Low Tides"
        more: dict[str, Any] = {"albumartists": names, "artists": names} if names else {}
        of: dict[str, Any] = {"artist": name, "albumartist": name, "mb_albumartistid": mbid}
        make(music / str(n) / "01.mp3", title="t", album=str(n), **of, **more)
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    await client.post("/api/libraries/1/artists/name", json={"mbid": mbid, "name": full})
    await idle(client)
    for n, names in enumerate(([full], [full], [full, "Marram"], ["Marram"], None)):
        media = MediaFile(str(music / str(n) / "01.mp3"))
        assert (media.artist, media.albumartist) == (full, full), n
        assert (media.artists, media.albumartists) == (names, names), n
    artists, _ = await shown(client)
    assert "ways" not in artists[mbid]


async def test_a_band_named_after_its_leader_keeps_its_name(client: Client, tmp_path: Path) -> None:
    mbid, music = "a4444444-0000-0000-0000-000000000000", tmp_path / "music" / "Season"
    band = "Ann Kite & The Season"
    for n, name in enumerate((band, band, band, "Ann Kite")):
        of: dict[str, Any] = {"albumartist": name, "mb_albumartistid": mbid}
        make(music / str(n) / "01.mp3", title="t", album=str(n), **of)
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    artists, _ = await shown(client)
    assert artists[mbid]["name"] == band
    assert [(w["name"], w["albums"]) for w in artists[mbid]["ways"]] == [(band, 3), ("Ann Kite", 1)]
    report = (await (await client.get("/api/libraries/1/report")).json())["report"]
    [section] = [s for s in report["sections"] if s["section"] == "names"]
    assert [f["title"] for f in section["findings"]] == [band]
