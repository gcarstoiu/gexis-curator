# SPDX-License-Identifier: GPL-3.0-or-later
"""Find a cover or an artist's picture from every service (decision 0063): what each service
offers, largest first; a service without its key, switched off or refusing; a cover chosen
from Edit handed back as an uploaded one is; one chosen from the album's panel, and an
artist's picture, written at once (decision 0064); an artist's picture with its credit; its
picture, background and biography apart in the preview; the log naming albums and artists
by number. Every service is a stand-in on this machine."""

import asyncio
import hashlib
import struct
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from answers_for_tests import answer as answered
from audio_for_tests import make
from mediafile import MediaFile

from gexis_curator import artists
from gexis_curator.access import Scrypt
from gexis_curator.app import JOBS_KEY, create_app
from gexis_curator.apply import APPLY_KEY
from gexis_curator.art import ART_KEY
from gexis_curator.artists import ARTISTS_KEY
from gexis_curator.config import Config
from gexis_curator.keys import KEYS_KEY
from gexis_curator.proposals import MATCH_KEY

Client = TestClient[web.Request, web.Application]
ClientMaker = Callable[[web.Application], Awaitable[Client]]
ServerMaker = Callable[[web.Application], Awaitable[TestServer]]
BAND = "a" + "1" * 7 + "-0000-0000-0000-000000000000"
RELEASE = "d" + "4" * 7 + "-0000-0000-0000-000000000000"
GROUP = "e" + "5" * 7 + "-0000-0000-0000-000000000000"
FOLDER = "Band/2001 - One"


def jpeg(width: int, height: int) -> bytes:
    """A JPEG's header as far as its size: enough for the curator to measure it."""
    frame = struct.pack(">HBHHB", 17, 8, height, width, 3) + b"\x01\x11\x00" * 3
    return b"\xff\xd8\xff\xc0" + frame + b"\xff\xd9"


def png(width: int, height: int) -> bytes:
    return (
        b"\x89PNG\r\n\x1a\n"
        + b"\x00\x00\x00\rIHDR"
        + struct.pack(">II", width, height)
        + b"\x08\x02\x00\x00\x00"
    )


PICTURES = {
    "front.jpg": jpeg(1200, 1200),
    "back.jpg": jpeg(1200, 1180),
    "group.jpg": jpeg(500, 500),
    "fan1.jpg": jpeg(1000, 1000),
    "fan2.png": png(1400, 1400),
    "thumb.jpg": jpeg(1000, 1000),
    "wide.jpg": jpeg(1920, 1080),
    "adb.jpg": jpeg(700, 700),
    "commons.jpg": jpeg(1000, 667),
}


async def never_breached(_password: str) -> bool:
    return False


async def idle(client: Client) -> None:
    for _ in range(400):
        if not client.app[JOBS_KEY].runnable():
            return
        await asyncio.sleep(0.05)
    raise TimeoutError


def services(seen: list[str]) -> web.Application:
    """The Cover Art Archive, fanart.tv, TheAudioDB, MusicBrainz, Wikidata and Commons."""
    app = web.Application()

    def base(request: web.Request) -> str:
        return f"http://{request.host}"

    async def picture(request: web.Request) -> web.Response:
        name = request.match_info["name"]
        kind = "image/png" if name.endswith(".png") else "image/jpeg"
        return web.Response(body=PICTURES[name], content_type=kind)

    async def caa_release(request: web.Request) -> web.Response:
        b = base(request)
        return web.json_response(
            {
                "images": [
                    {
                        "types": ["Front"],
                        "front": True,
                        "image": f"{b}/img/front.jpg",
                        "thumbnails": {"1200": f"{b}/img/front.jpg"},
                    },
                    {
                        "types": ["Back"],
                        "back": True,
                        "image": f"{b}/img/back.jpg",
                        "thumbnails": {},
                    },
                    # Not on the service's own hosts: never fetched.
                    {
                        "types": ["Booklet"],
                        "image": "https://elsewhere.example/x.jpg",
                        "thumbnails": {},
                    },
                ]
            }
        )

    async def caa_group(request: web.Request) -> web.Response:
        return web.json_response(
            {"images": [{"front": True, "thumbnails": {"1200": f"{base(request)}/img/group.jpg"}}]}
        )

    async def fanart_album(request: web.Request) -> web.Response:
        seen.append("fanart:" + request.headers.get("api-key", ""))
        if request.headers.get("api-key") != "FANARTKEY":
            return web.json_response({"error": "key"}, status=401)
        b = base(request)
        covers = [
            {"url": f"{b}/img/fan1.jpg", "likes": 3},
            {"url": f"{b}/img/fan2.png", "likes": 5},
        ]
        return web.json_response({"albums": {GROUP: {"albumcover": covers}}})

    async def fanart_artist(request: web.Request) -> web.Response:
        b = base(request)
        return web.json_response(
            {
                "artistthumb": [{"url": f"{b}/img/thumb.jpg", "likes": 1}],
                "artistbackground": [{"url": f"{b}/img/wide.jpg", "likes": 1}],
            }
        )

    async def audiodb_album(_request: web.Request) -> web.Response:
        return web.json_response({"error": "busy"}, status=503)

    async def audiodb_artist(request: web.Request) -> web.Response:
        return web.json_response(
            {"lookup": [{"idArtist": "9", "strArtistThumb": f"{base(request)}/img/adb.jpg"}]}
        )

    async def musicbrainz_artist(_request: web.Request) -> web.Response:
        return web.json_response(
            {
                "relations": [
                    {
                        "type": "image",
                        "url": {
                            "resource": "https://commons.wikimedia.org/wiki/File:Band_live.jpg"
                        },
                    }
                ]
            }
        )

    async def commons(request: web.Request) -> web.Response:
        assert request.query["titles"] == "File:Band live.jpg"
        return web.json_response(
            {
                "query": {
                    "pages": {
                        "1": {
                            "imageinfo": [
                                {
                                    "mime": "image/jpeg",
                                    "url": f"{base(request)}/img/commons.jpg",
                                    "thumburl": f"{base(request)}/img/commons.jpg",
                                    "descriptionurl": "https://commons.wikimedia.org/wiki/File:Band_live.jpg",
                                    "extmetadata": {
                                        "Artist": {"value": "<a href='x'>A. Photographer</a>"},
                                        "LicenseShortName": {"value": "CC BY-SA 4.0"},
                                    },
                                }
                            ]
                        }
                    }
                }
            }
        )

    app.router.add_get("/img/{name}", picture)
    app.router.add_get(f"/caa/release/{RELEASE}", caa_release)
    app.router.add_get(f"/caa/release-group/{GROUP}", caa_group)
    app.router.add_get(f"/fanart/music/albums/{GROUP}", fanart_album)
    app.router.add_get(f"/fanart/music/{BAND}", fanart_artist)
    app.router.add_get(f"/audiodb/lookup/album_mb/{GROUP}", audiodb_album)
    app.router.add_get(f"/audiodb/lookup/artist_mb/{BAND}", audiodb_artist)
    app.router.add_get(f"/ws/2/artist/{BAND}", musicbrainz_artist)
    app.router.add_get("/commons", commons)
    return app


@pytest.fixture
async def setup(
    aiohttp_client: ClientMaker, aiohttp_server: ServerMaker, tmp_path: Path
) -> tuple[Client, list[str], Path]:
    music = tmp_path / "music"
    for name in ("01.mp3", "02.mp3"):
        make(
            music / FOLDER / name,
            title="t",
            album="One",
            albumartist="Band",
            mb_albumartistid=BAND,
            mb_albumid=RELEASE,
            mb_releasegroupid=GROUP,
        )
    (music / FOLDER / "folder.jpg").write_bytes(jpeg(300, 300))
    (tmp_path / "config").mkdir()
    config = Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=(music,))
    client = await aiohttp_client(
        create_app(config, cost=Scrypt(n=2**10), breach_check=never_breached)
    )
    password = "a fairly long test passphrase"
    await client.post("/api/setup", json={"password": password, "again": password})
    body = {"folder": str(music), "mode": "inplace", "copy_to": None, "players": ["lyrion"]}
    await client.post("/api/libraries", json=body)
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    seen: list[str] = []
    server = await aiohttp_server(services(seen))
    b = f"http://127.0.0.1:{server.port}"
    art = client.app[ART_KEY]
    art.caa, art.fanart, art.audiodb = f"{b}/caa/", f"{b}/fanart/", f"{b}/audiodb/"
    art.commons, art.hosts = f"{b}/commons", ("127.0.0.1",)
    client.app[ARTISTS_KEY].server = lambda: {"host": f"127.0.0.1:{server.port}", "https": False}
    return client, seen, music


async def candidates_of(client: Client, path: str) -> tuple[int, Any]:
    response = await client.get(path)
    return response.status, await answered(response)


async def test_covers_from_every_service_largest_first(
    setup: tuple[Client, list[str], Path],
) -> None:
    client, seen, _music = setup
    client.app[KEYS_KEY].keys.put("fanart", "FANARTKEY")
    client.app[KEYS_KEY].keys.put("theaudiodb", "ADBKEY")
    q = f"folder={FOLDER}"
    sources = (await (await client.get(f"/api/libraries/1/album/art/sources?{q}")).json())[
        "sources"
    ]
    assert [(s["id"], s["state"]) for s in sources] == [
        ("caa", "ready"),
        ("fanart", "ready"),
        ("theaudiodb", "ready"),
        ("here", "ready"),
    ]
    status, caa = await candidates_of(client, f"/api/libraries/1/album/art?{q}&source=caa")
    assert status == 200
    # This release's front and back, then its release group's; the booklet elsewhere left out.
    assert [(c["kind"], c["width"], c["height"], c["note"]) for c in caa["candidates"]] == [
        ("front", 1200, 1200, "this release"),
        ("back", 1200, 1180, "this release"),
        ("front", 500, 500, "another release of the album"),
    ]
    status, fan = await candidates_of(client, f"/api/libraries/1/album/art?{q}&source=fanart")
    assert [(c["width"], c["png"]) for c in fan["candidates"]] == [(1400, True), (1000, False)]
    assert seen == ["fanart:FANARTKEY"]
    status, adb = await candidates_of(client, f"/api/libraries/1/album/art?{q}&source=theaudiodb")
    assert (status, adb) == (502, {"error": "unanswered"})
    refused = await (await client.get(f"/api/libraries/1/album/art?{q}&source=theaudiodb")).json()
    assert refused["message"] == "answered with an error (HTTP 503). Try again later."
    status, here = await candidates_of(client, f"/api/libraries/1/album/art?{q}&source=here")
    assert [(c["name"], c["width"]) for c in here["candidates"]] == [("folder.jpg", 300)]
    # The page sees each picture from the curator only.
    shown = await client.get(caa["candidates"][0]["url"])
    assert shown.status == 200 and await shown.read() == PICTURES["front.jpg"]
    assert (await client.get(here["candidates"][0]["url"])).status == 200


async def test_an_album_waiting_in_the_preview_is_looked_up_by_its_release(
    setup: tuple[Client, list[str], Path],
) -> None:
    """George's rc.13 findings: an album matched but not yet applied has no IDs in its files;
    Change the cover… in the preview looks covers up by the release waiting for it."""
    client, _seen, music = setup
    client.app[KEYS_KEY].keys.put("fanart", "FANARTKEY")
    for name in ("01.mp3", "02.mp3"):
        media = MediaFile(str(music / FOLDER / name))
        media.mb_albumid = media.mb_releasegroupid = None
        media.save()
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    q = f"folder={FOLDER}"

    async def states() -> dict[str, str]:
        got = await (await client.get(f"/api/libraries/1/album/art/sources?{q}")).json()
        return {s["id"]: s["state"] for s in got["sources"]}

    assert (await states())["caa"] == "no id"
    chosen: dict[str, Any] = {"release": RELEASE, "changes": [], "cover": None}
    candidates = [{"release": RELEASE, "release_group": GROUP}]
    client.app[MATCH_KEY].proposals.keep(1, FOLDER, "sure", candidates, chosen, {}, None)
    assert (await states())["caa"] == "ready" and (await states())["fanart"] == "ready"
    status, caa = await candidates_of(client, f"/api/libraries/1/album/art?{q}&source=caa")
    assert status == 200 and caa["candidates"]


async def test_no_key_or_switched_off_is_said_and_not_asked(
    setup: tuple[Client, list[str], Path],
) -> None:
    client, seen, _music = setup
    order = [
        {"id": "caa", "on": False},
        {"id": "fanart", "on": True},
        {"id": "theaudiodb", "on": True},
    ]
    assert (
        await client.post("/api/sources?profile=1", json={"topic": "cover", "sources": order})
    ).status == 200
    q = f"folder={FOLDER}"
    sources = (await (await client.get(f"/api/libraries/1/album/art/sources?{q}")).json())[
        "sources"
    ]
    said = {s["id"]: (s["state"], s["note"]) for s in sources}
    assert said["caa"] == ("off", "switched off in the library’s profile, in Settings → Profiles")
    assert said["fanart"] == ("no key", "no key: add one in Settings → Services and keys")
    response = await client.get(f"/api/libraries/1/album/art?{q}&source=fanart")
    assert response.status == 409
    assert (await response.json())["message"] == "no key: add one in Settings → Services and keys."
    assert seen == []


async def test_a_cover_chosen_waits_in_the_preview_as_an_upload_does(
    setup: tuple[Client, list[str], Path],
) -> None:
    client, _seen, _music = setup
    client.app[KEYS_KEY].keys.put("fanart", "FANARTKEY")
    q = f"folder={FOLDER}"
    fan = (await (await client.get(f"/api/libraries/1/album/art?{q}&source=fanart")).json())[
        "candidates"
    ]
    chose = await client.post(
        "/api/libraries/1/album/art/choose", json={"folder": FOLDER, "id": fan[0]["id"]}
    )
    assert chose.status == 200
    chosen = await chose.json()
    name = hashlib.sha256(PICTURES["fan2.png"]).hexdigest() + ".png"
    assert chosen["cover"] == {"upload": name} and (chosen["width"], chosen["height"]) == (
        1400,
        1400,
    )
    edited = await client.post(
        "/api/libraries/1/edit", json={"folders": [FOLDER], "album": {}, "cover": chosen["cover"]}
    )
    assert edited.status == 202
    await idle(client)
    found = client.app[MATCH_KEY].proposals.find(1, FOLDER)
    assert found is not None and found["state"] == "edited"
    assert str(found["chosen"]["cover_path"]).endswith(name)
    # The log names the album by its number, never by its folder.
    log = await (await client.get("/api/diagnostics/log", params={"q": "cover from"})).json()
    said = [e for e in log["entries"] if e["message"].startswith("A cover from fanart.tv")]
    assert said and said[0]["album"] == 1 and "Band" not in said[0]["message"]
    gone = await client.post(
        "/api/libraries/1/album/art/choose", json={"folder": FOLDER, "id": "0" * 32}
    )
    assert gone.status == 409


async def test_a_cover_chosen_from_the_panel_is_written_at_once(
    setup: tuple[Client, list[str], Path],
) -> None:
    """George, decision 0064: written now, only the cover, its undo record kept; the match
    waiting for the album stays waiting, untouched, and keeps the cover chosen."""
    client, _seen, music = setup
    client.app[KEYS_KEY].keys.put("fanart", "FANARTKEY")
    proposals = client.app[MATCH_KEY].proposals
    seen = client.app[MATCH_KEY].libraries.signature(1, FOLDER)
    chosen = {
        "release": RELEASE,
        "changes": [{"file": "01.mp3", "tags": [{"field": "title", "from": "t", "to": "Tide"}]}],
        "cover": {"source": "caa"},
    }
    proposals.keep(1, FOLDER, "sure", [], chosen, {"seen": seen}, None)
    q = f"folder={FOLDER}"
    fan = (await (await client.get(f"/api/libraries/1/album/art?{q}&source=fanart")).json())[
        "candidates"
    ]
    # An older cover file in the other format, as another program left it (rc.13 walk).
    old_cover = b"\xff\xd8 an older cover"
    (music / FOLDER / "Cover.JPG").write_bytes(old_cover)
    had_png = (music / FOLDER / "cover.png").exists()
    wrote = await client.post(
        "/api/libraries/1/album/art/write", json={"folder": FOLDER, "id": fan[0]["id"]}
    )
    assert wrote.status == 202
    job = (await wrote.json())["job"]
    assert job["kind"] == "apply" and job["params"]["cover_only"]
    await idle(client)
    for name in ("01.mp3", "02.mp3"):
        assert [i.data for i in MediaFile(str(music / FOLDER / name)).images] == [
            PICTURES["fan2.png"]
        ]
        assert MediaFile(str(music / FOLDER / name)).title == "t"  # the match's title waits
    assert (music / FOLDER / "cover.png").read_bytes() == PICTURES["fan2.png"]
    assert not (music / FOLDER / "Cover.JPG").exists()  # one cover file, not two
    waiting = proposals.find(1, FOLDER)
    assert waiting is not None and waiting["state"] == "sure" and waiting["chosen"] == chosen
    assert waiting["detail"]["seen"] == client.app[MATCH_KEY].libraries.signature(1, FOLDER)
    apply = client.app[APPLY_KEY]
    assert apply.undo.folders(job["id"]) == [FOLDER]
    assert apply.hand_cover(1, FOLDER)
    # Put back from Jobs: the files as they were; the match still waits.
    assert (await client.post(f"/api/jobs/{job['id']}/undo", json={})).status == 202
    await idle(client)
    assert not MediaFile(str(music / FOLDER / "01.mp3")).images
    assert (music / FOLDER / "Cover.JPG").read_bytes() == old_cover
    assert (music / FOLDER / "cover.png").exists() == had_png
    after = proposals.find(1, FOLDER)
    assert after is not None and after["state"] == "sure"
    assert not apply.hand_cover(1, FOLDER)
    # An album being applied takes no cover now.
    assert after is not None
    proposals.set_state(after["id"], "applying")
    busy = await client.post(
        "/api/libraries/1/album/art/write", json={"folder": FOLDER, "id": fan[0]["id"]}
    )
    assert busy.status == 409
    assert (await busy.json())["message"] == "that album is being written now: see Jobs."


async def test_one_cover_file_even_when_the_cover_is_the_same(
    setup: tuple[Client, list[str], Path],
) -> None:
    """The rc.13 walk: the cover written again, as an apply of the same cover does, still
    leaves one cover file: an older one in the other format goes, kept for Undo."""
    client, _seen, music = setup
    client.app[KEYS_KEY].keys.put("fanart", "FANARTKEY")
    q = f"folder={FOLDER}"
    fan = (await (await client.get(f"/api/libraries/1/album/art?{q}&source=fanart")).json())[
        "candidates"
    ]
    body = {"folder": FOLDER, "id": fan[0]["id"]}
    assert (await client.post("/api/libraries/1/album/art/write", json=body)).status == 202
    await idle(client)
    assert (music / FOLDER / "cover.png").read_bytes() == PICTURES["fan2.png"]
    (music / FOLDER / "cover.jpg").write_bytes(b"\xff\xd8 left by another program")
    await client.post("/api/libraries/1/scan", json={})
    await idle(client)
    assert (music / FOLDER / "cover.png").read_bytes() == PICTURES["fan2.png"]  # the same
    again = await client.post("/api/libraries/1/album/art/write", json=body)
    assert again.status == 202
    await idle(client)
    assert (music / FOLDER / "cover.png").read_bytes() == PICTURES["fan2.png"]
    assert not (music / FOLDER / "cover.jpg").exists()


async def test_an_artist_picture_uploaded_is_written_at_once(
    setup: tuple[Client, list[str], Path],
) -> None:
    client, _seen, music = setup
    q = f"mbid={BAND}&topic=picture"
    refused = await client.post(
        f"/api/libraries/1/artists/art/upload?{q}",
        data=png(800, 800),
        headers={"Content-Type": "image/png"},
    )
    assert refused.status == 415
    assert (await refused.json())[
        "message"
    ] == "an artist’s pictures are written as JPEG. Choose a JPEG."
    sent = await client.post(
        f"/api/libraries/1/artists/art/upload?{q}",
        data=jpeg(800, 800),
        headers={"Content-Type": "image/jpeg"},
    )
    assert sent.status == 202
    await idle(client)
    for name in artists.PICTURES:
        assert (music / "Band" / name).read_bytes() == jpeg(800, 800)
    artist = client.app[ARTISTS_KEY].artists.all(1)[BAND]
    assert artist["state"] == "written"
    assert artist["detail"]["picture"]["source"] == "Uploaded"
    assert (artist["detail"]["picture"]["width"], artist["detail"]["name"]) == (800, "Band")
    # Put back removes what was written.
    assert (
        await client.post("/api/libraries/1/artists/put-back", json={"artists": [artist["id"]]})
    ).status == 202
    await idle(client)
    assert not (music / "Band" / "folder.jpg").exists()
    # Chosen by hand and put back, it is gone: nothing waits to be written (decision 0082).
    after = client.app[ARTISTS_KEY].artists.all(1)[BAND]
    assert after["state"] == "undone" and "picture" not in after["detail"]
    assert after["detail"]["waiting"] == []


async def test_a_picture_written_by_hand_is_looked_up_for_what_it_lacks(
    setup: tuple[Client, list[str], Path],
) -> None:
    """An artist whose picture was written by hand is still looked up by Find them for its
    biography and background; the look-up's own picture is never offered over it."""
    client, _seen, music = setup
    sent = await client.post(
        f"/api/libraries/1/artists/art/upload?mbid={BAND}&topic=picture",
        data=jpeg(800, 800),
        headers={"Content-Type": "image/jpeg"},
    )
    assert sent.status == 202
    await idle(client)
    service = client.app[ARTISTS_KEY]
    library = service.libraries.get(1)
    assert library is not None
    wanted = artists.wanted_of(await service.listed_now(library))
    assert [a["mbid"] for a in wanted] == [BAND]
    plan = await (await client.get("/api/libraries/1/artists/plan")).json()
    assert plan["artists"] == 1
    # The look-up's answer: its own picture, a background and a biography.
    answer = {
        "state": "found",
        "facts": {"name": "Band"},
        "picture": {"staged": "theirs.jpg", "source": "fanart.tv", "page": "", "licence": ""},
        "background": {"staged": "bg.jpg", "source": "fanart.tv", "page": "", "licence": ""},
        "bio": {"text": "A made-up band.", "source": "Wikipedia", "page": "", "licence": ""},
    }
    job = {"params": {"library": 1, "names": {BAND: "Band"}}}
    hooks = artists.artist_hooks(service)
    assert hooks.record is not None
    hooks.record(job, BAND, "done", answer)
    now = service.artists.all(1)[BAND]
    assert now["state"] == "found"
    assert now["detail"]["waiting"] == ["background", "bio"]
    assert now["detail"]["picture"]["source"] == "Uploaded"
    assert {w["name"] for w in now["detail"]["written"]} == set(artists.PICTURES)
    assert (music / "Band" / "folder.jpg").read_bytes() == jpeg(800, 800)
    # Looked up now, it isn't again; and a look-up that fails keeps what was written.
    assert artists.wanted_of(await service.listed_now(library)) == []
    hooks.record(job, BAND, "failed", "no answer")
    after = service.artists.all(1)[BAND]
    assert after["state"] == "written"
    assert {w["name"] for w in after["detail"]["written"]} == set(artists.PICTURES)


async def test_picture_background_and_biography_wait_apart(
    setup: tuple[Client, list[str], Path],
) -> None:
    """George, decision 0064: each applied or removed on its own; Apply all takes what
    still waits."""
    client, _seen, music = setup
    service = client.app[ARTISTS_KEY]
    service.staging.mkdir(parents=True, exist_ok=True)
    (service.staging / "p.jpg").write_bytes(jpeg(900, 900))
    (service.staging / "b.jpg").write_bytes(jpeg(1920, 1080))
    detail = {
        "name": "Band",
        "facts": {"name": "Band"},
        "picture": {"staged": "p.jpg", "source": "fanart.tv", "page": "", "licence": ""},
        "background": {"staged": "b.jpg", "source": "TheAudioDB", "page": "", "licence": ""},
        "bio": {"text": "A made-up band.", "source": "Wikipedia", "page": "", "licence": ""},
        "waiting": ["picture", "background", "bio"],
    }
    service.artists.keep(1, BAND, "found", detail)
    artist = service.artists.all(1)[BAND]["id"]
    one = await client.post(
        "/api/libraries/1/artists/apply", json={"artists": [artist], "topics": ["background"]}
    )
    assert one.status == 202
    await idle(client)
    assert (music / "Band" / artists.BACKGROUND).read_bytes() == jpeg(1920, 1080)
    assert not (music / "Band" / "folder.jpg").exists()
    assert not (music / "Band" / artists.NFO).exists()
    now = service.artists.all(1)[BAND]
    assert now["state"] == "found" and now["detail"]["waiting"] == ["picture", "bio"]
    # The biography removed: the picture still waits.
    gone = await client.post(f"/api/artists/{artist}/dismiss", json={"topics": ["bio"]})
    assert gone.status == 200
    now = service.artists.all(1)[BAND]
    assert now["state"] == "found" and now["detail"]["waiting"] == ["picture"]
    # Apply all: what still waits, the picture; the biography stays unwritten.
    assert (
        await client.post("/api/libraries/1/artists/apply", json={"artists": [artist]})
    ).status == 202
    await idle(client)
    assert (music / "Band" / "folder.jpg").read_bytes() == jpeg(900, 900)
    assert not (music / "Band" / artists.NFO).exists()
    now = service.artists.all(1)[BAND]
    assert now["state"] == "written" and now["detail"]["waiting"] == []
    written = sorted(w["name"] for w in now["detail"]["written"])
    assert written == sorted([*artists.PICTURES, artists.BACKGROUND])
    nothing = await client.post(
        "/api/libraries/1/artists/apply", json={"artists": [artist], "topics": ["bio"]}
    )
    assert nothing.status == 409


async def test_an_artist_picture_from_commons_keeps_its_credit(
    setup: tuple[Client, list[str], Path],
) -> None:
    client, _seen, _music = setup
    client.app[KEYS_KEY].keys.put("fanart", "FANARTKEY")
    q = f"mbid={BAND}&topic=picture"
    sources = (await (await client.get(f"/api/libraries/1/artists/art/sources?{q}")).json())[
        "sources"
    ]
    assert [(s["id"], s["state"]) for s in sources] == [
        ("fanart", "ready"),
        ("theaudiodb", "no key"),
        ("commons", "ready"),
    ]
    status, found = await candidates_of(client, f"/api/libraries/1/artists/art?{q}&source=commons")
    assert status == 200
    (one,) = found["candidates"]
    assert one["credit"] == {
        "source": "Wikimedia Commons",
        "page": "https://commons.wikimedia.org/wiki/File:Band_live.jpg",
        "author": "A. Photographer",
        "licence": "CC BY-SA 4.0",
    }
    chose = await client.post(
        "/api/libraries/1/artists/art/choose",
        json={"mbid": BAND, "topic": "picture", "id": one["id"]},
    )
    assert chose.status == 202
    await idle(client)
    music = setup[2]
    assert (music / "Band" / "folder.jpg").read_bytes() == PICTURES["commons.jpg"]
    artist = client.app[ARTISTS_KEY].artists.all(1)[BAND]
    assert artist["state"] == "written"
    assert artist["detail"]["picture"]["author"] == "A. Photographer"
    assert artist["detail"]["picture"]["licence"] == "CC BY-SA 4.0"
    shown = await client.get(f"/api/artists/{artist['id']}/picture")
    assert shown.status == 200 and await shown.read() == PICTURES["commons.jpg"]
    # A background from fanart.tv, beside the picture.
    status, wide = await candidates_of(
        client, f"/api/libraries/1/artists/art?mbid={BAND}&topic=background&source=fanart"
    )
    assert [(c["width"], c["height"]) for c in wide["candidates"]] == [(1920, 1080)]
    chose = await client.post(
        "/api/libraries/1/artists/art/choose",
        json={"mbid": BAND, "topic": "background", "id": wide["candidates"][0]["id"]},
    )
    assert chose.status == 202
    await idle(client)
    assert (music / "Band" / artists.BACKGROUND).read_bytes() == PICTURES["wide.jpg"]
    detail = client.app[ARTISTS_KEY].artists.all(1)[BAND]["detail"]
    assert detail["picture"]["source"] == "Wikimedia Commons"
    assert detail["background"]["source"] == "fanart.tv"
    log = await (await client.get("/api/diagnostics/log", params={"q": "chosen for artist"})).json()
    assert log["entries"] and all("Band" not in e["message"] for e in log["entries"])


def test_only_the_curators_own_file_gives_way(tmp_path: Path) -> None:
    """A picture written before, still as written, is replaced by the new one; the user's
    own file never is."""
    here = tmp_path / "music" / "Band"
    here.mkdir(parents=True)
    old = jpeg(500, 500)
    (here / "folder.jpg").write_bytes(old)
    (here / "artist.jpg").write_bytes(b"the user's own")
    staging = tmp_path / "staging"
    staging.mkdir()
    new = jpeg(1000, 1000)
    (staging / "new.jpg").write_bytes(new)
    written = [
        {"name": "folder.jpg", "sha256": hashlib.sha256(old).hexdigest()},
        {"name": "artist.jpg", "sha256": hashlib.sha256(b"something else").hexdigest()},
    ]
    params = {
        "root": str(tmp_path / "music"),
        "folder": "Band",
        "action": "write",
        "staging": str(staging),
        "picture": "new.jpg",
        "written": written,
    }
    result = artists.artist_files("1", params, None)  # type: ignore[arg-type]
    assert result["state"] == "written"
    assert [w["name"] for w in result["written"]] == ["folder.jpg"]
    assert result["skipped"] == ["artist.jpg"]
    assert (here / "folder.jpg").read_bytes() == new
    assert (here / "artist.jpg").read_bytes() == b"the user's own"
