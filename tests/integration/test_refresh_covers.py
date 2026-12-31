# SPDX-License-Identifier: GPL-3.0-or-later
"""Refresh finds the covers that Find a cover finds: the same cases put to both, over stand-ins
that have release groups, pictures of every shape, refusals by address and failures that pass
(covers_for_tests.py). Made-up names only; the real services are never asked."""

import json
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from covers_for_tests import KINDS, Covers, asked, forget, seen, shot
from mediafile import Image, ImageType, MediaFile
from refreshed_for_tests import release, tell
from test_refresh import HOSTS, PASSWORD, TIDE, Curator, album, never_breached
from world_for_tests import WORLD, ident

from gexis_curator.access import Scrypt
from gexis_curator.app import create_app
from gexis_curator.art import ART_KEY
from gexis_curator.config import Config
from gexis_curator.fresh import FRESH_KEY
from gexis_curator.keys import KEYS_KEY

RELEASE, GROUP, OTHER = ident("Tide"), ident("Tide group"), ident("Tide, another edition")
CAA_FIRST = ("caa", "fanart", "theaudiodb")
FANART_FIRST = ("fanart", "caa", "theaudiodb")
FRESH: dict[str, Any] = dict(covers={}, groups={}, fanart={}, audiodb={}, no_thumbs=[], fail=[])
Made = Callable[[], Awaitable[Curator]]


@pytest.fixture
async def made(aiohttp_client: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Made:
    """The curator over what is in the folder "music" by then, its jobs asking the stand-ins."""
    (tmp_path / "world").mkdir()
    (tmp_path / "config").mkdir()
    (tmp_path / "music").mkdir()
    monkeypatch.setenv(WORLD, str(tmp_path / "world"))
    tell(releases={ident("Tide"): release("Tide", TIDE)}, **FRESH)

    async def make() -> Curator:
        root = tmp_path / "music"
        client = await aiohttp_client(
            create_app(
                Config(8484, tmp_path / "config", tmp_path / "no-ui", folders=(root,)),
                cost=Scrypt(n=2**10),
                breach_check=never_breached,
                kinds=KINDS,
                intervals=dict.fromkeys(HOSTS, 0.0),
            )
        )
        curator = Curator(client, root)
        await curator.post("/api/setup", {"password": PASSWORD, "again": PASSWORD})
        body = {"folder": str(root), "mode": "inplace", "players": ["lyrion"]}
        await curator.post("/api/libraries", body)
        await curator.post("/api/libraries/1/scan", {})
        await curator.idle()
        return curator

    return make


# name: what is there, what the services have, the order, and anything done to the files; then
# what Refresh comes to: new, the unit's state, what it says (a source, or none/unused/same/away
# and a part of its words), and the covers in the tracks afterwards.
CASES: dict[str, dict[str, Any]] = {
    "00 both find it": dict(
        there=(1, 300),
        world=dict(covers={RELEASE: [1, 900]}),
        new=1,
        source="caa",
        sizes=[900, 900],
    ),
    "01 release has none, its group does": dict(
        world=dict(groups={GROUP: [1, 900]}), new=1, source="caa", sizes=[900, 900]
    ),
    "02 the same, with a small one there": dict(
        there=(1, 300), world=dict(groups={GROUP: [1, 900]}), new=1, source="caa", sizes=[900, 900]
    ),
    "03 archive's is 400 px, fanart.tv's 1000": dict(
        world=dict(covers={RELEASE: [1, 400]}, fanart={GROUP: [[[1, 1000], 1]]}),
        new=1,
        source="fanart",
        sizes=[1000, 1000],
    ),
    "04 archive's isn't square, fanart.tv's is": dict(
        world=dict(covers={RELEASE: [1, 1000, 900]}, fanart={GROUP: [[[1, 1000], 1]]}),
        new=1,
        source="fanart",
        sizes=[1000, 1000],
    ),
    "05 archive's isn't square, no other source": dict(
        world=dict(covers={RELEASE: [1, 1000, 900]}),
        says="unused",
        words="1,000 × 900 px, not square",
        sizes=[0, 0],
    ),
    "06 archive lists one, gives no 1200 nor 500 of it": dict(
        world=dict(covers={RELEASE: [1, 900]}, no_thumbs=[RELEASE]),
        new=1,
        source="caa",
        sizes=[900, 900],
    ),
    "07 archive busy, fanart.tv has one": dict(
        world=dict(
            covers={RELEASE: [1, 900]},
            fanart={GROUP: [[[2, 1000], 1]]},
            fail=[["coverartarchive", 503, 0]],
        ),
        new=1,
        source="fanart",
        sizes=[1000, 1000],
    ),
    "08 archive busy once, then answers": dict(
        world=dict(covers={RELEASE: [1, 900]}, fail=[["coverartarchive", 503, 1]]),
        new=1,
        source="caa",
        sizes=[900, 900],
    ),
    "09 archive times out once, then answers": dict(
        world=dict(covers={RELEASE: [1, 900]}, fail=[["coverartarchive", "timeout", 1]]),
        new=1,
        source="caa",
        sizes=[900, 900],
    ),
    "10 archive's error 500 on the picture once": dict(
        world=dict(covers={RELEASE: [1, 900]}, fail=[["front-1200", 500, 1]]),
        new=1,
        source="caa",
        sizes=[900, 900],
    ),
    "11 found, then busy as it would be fetched again": dict(
        world=dict(covers={RELEASE: [1, 900]}, second=True), new=1, source="caa", sizes=[900, 900]
    ),
    "12 the first source's is smaller than the one there": dict(
        there=(1, 700),
        order=FANART_FIRST,
        world=dict(covers={RELEASE: [1, 1200]}, fanart={GROUP: [[[1, 600], 1]]}),
        new=1,
        source="caa",
        sizes=[1200, 1200],
    ),
    "13 fanart.tv's best liked is 400 px, its next 1400": dict(
        order=FANART_FIRST,
        world=dict(fanart={GROUP: [[[1, 400], 9], [[1, 1400], 2]]}),
        new=1,
        source="fanart",
        sizes=[1400, 1400],
    ),
    "14 fanart.tv refuses its key; archive has one": dict(
        order=FANART_FIRST,
        world=dict(covers={RELEASE: [1, 900]}, fail=[["webservice.fanart", 401, 0]]),
        new=1,
        source="caa",
        sizes=[900, 900],
    ),
    "15 only a large back cover in the tracks": dict(
        back=(7, 1500),
        world=dict(covers={RELEASE: [1, 900]}),
        new=1,
        source="caa",
        sizes=[900, 900],
    ),
    "16 another flat cover there, same size": dict(
        there=("#101010", 900),
        world=dict(covers={RELEASE: ["#f0e0d0", 900]}),
        new=1,
        source="caa",
        sizes=[900, 900],
    ),
    "17 the first file is of another edition": dict(
        odd=True, world=dict(covers={RELEASE: [1, 900]}), new=1, source="caa", sizes=[900, 900]
    ),
    "18 a picture in the album's folder only": dict(
        scan=True, world=dict(), says="none", sizes=[0, 0]
    ),
    "19 a larger picture there": dict(
        there=(3, 1500),
        world=dict(covers={RELEASE: [1, 1200]}),
        says="same",
        larger=True,
        sizes=[1500, 1500],
    ),
    "20 nothing anywhere": dict(world=dict(), says="none", sizes=[0, 0]),
    "21 its picture answers 503": dict(
        world=dict(covers={RELEASE: [1, 900]}, fail=[["1-1200", 503, 0]]),
        says="away",
        words="was busy",
        sizes=[0, 0],
    ),
    "22 release has 538 px, its group 1200": dict(
        world=dict(covers={RELEASE: [1, 538, 545]}, groups={GROUP: [1, 1200]}),
        new=1,
        source="caa",
        sizes=[1200, 1200],
    ),
    "23 a cover there, the first source busy": dict(
        there=(1, 600),
        order=FANART_FIRST,
        world=dict(covers={RELEASE: [2, 900]}, fail=[["webservice.fanart", 503, 0]]),
        says="away",
        words="fanart.tv was busy",
        sizes=[600, 600],
    ),
}


def _size(data: bytes | None) -> int:
    from gexis_curator.applying import dimensions

    return min(dimensions(data) or (0, 0)) if data else 0


async def _set_up(curator: Curator, tmp_path: Path, case: dict[str, Any]) -> None:
    root = tmp_path / "music"
    curator.client.app[KEYS_KEY].keys.put("fanart", "made-up-key")
    await curator.identified("Tide")
    if case.get("back"):
        for f in sorted((root / "Tide").glob("0*")):
            m = MediaFile(str(f))
            m.images = [Image(shot(*case["back"]), type=ImageType.back)]
            m.save()
    if case.get("odd"):
        m = MediaFile(str(root / "Tide" / "01 Song.flac"))
        m.mb_albumid = OTHER
        m.save()
    if case.get("scan"):
        (root / "Tide" / "scan 01.jpg").write_bytes(shot(1, 1000))
    if any(case.get(k) for k in ("back", "odd", "scan")):
        await curator.post("/api/libraries/1/scan", {})
        await curator.idle()
    sources = [{"id": s, "on": True} for s in case.get("order", CAA_FIRST)]
    await curator.post("/api/sources?profile=1", {"topic": "cover", "sources": sources})
    world = {k: v for k, v in case["world"].items() if k != "second"}
    if case["world"].get("second"):
        world["fail"] = []
    tell(**{**FRESH, **world})


async def _find_a_cover(
    curator: Curator, tmp_path: Path, aiohttp_server: Any, monkeypatch: pytest.MonkeyPatch
) -> dict[str, Any]:
    """Find a cover, over a server here that answers as the same stand-ins do: what each source
    lists, and how many pictures it couldn't read."""
    here = tmp_path / "world"

    async def every(request: web.Request) -> web.Response:
        host, _, path = request.path.lstrip("/").partition("/")
        base = f"http://{request.host}/"
        try:
            status, kind, body = Covers(here).answer(f"https://{host}/{path}")
        except Exception:
            request.transport.close()  # type: ignore[union-attr]
            return web.Response()
        if kind == "application/json":
            body = body.replace(b"https://", base.encode())
        return web.Response(status=status, body=body, content_type=kind)

    app = web.Application()
    app.router.add_get("/{at:.*}", every)
    server = await aiohttp_server(app)
    monkeypatch.setattr("gexis_curator.outside.is_public", lambda _host: True)
    at = f"http://127.0.0.1:{server.port}"
    art = curator.client.app[ART_KEY]
    art.caa, art.fanart = f"{at}/coverartarchive.org/", f"{at}/webservice.fanart.tv/v3/"
    art.hosts = ("127.0.0.1",)
    out: dict[str, Any] = {}
    listed = await (
        await curator.client.get("/api/libraries/1/album/art/sources?folder=Tide")
    ).json()
    for s in listed["sources"]:
        if s["state"] != "ready":
            continue
        got = await curator.client.get(f"/api/libraries/1/album/art?folder=Tide&source={s['id']}")
        out[s["id"]] = (got.status, await got.json())
    return out


@pytest.mark.parametrize("name", CASES, ids=lambda n: n[:2])
async def test_refresh_and_find_a_cover_agree(
    name: str, made: Made, tmp_path: Path, aiohttp_server: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    case = CASES[name]
    there = shot(*case["there"]) if case.get("there") else None
    album(tmp_path / "music", "Tide", "Tide", TIDE, cover=there)
    tell(**FRESH)
    curator = await made()
    await _set_up(curator, tmp_path, case)

    forget()
    single = await _find_a_cover(curator, tmp_path, aiohttp_server, monkeypatch)
    forget()
    if case["world"].get("second"):
        # The picture is given once, and refused as it is asked for again.
        real = tmp_path / "world" / "world.json"
        known = json.loads(real.read_text())
        known["after_first"] = True
        real.write_text(json.dumps(known))
    group = (
        await curator.post(
            "/api/libraries/1/refresh", {"of": "all", "kinds": ["covers"], "mine": False}
        )
    )["group"]
    await curator.idle()
    run = await (await curator.client.get(f"/api/libraries/1/refresh/{group}")).json()
    [kind] = run["kinds"]
    found = curator.client.app[FRESH_KEY].run(group)
    assert found is not None
    job = found[1]["jobs"]["covers"]
    unit = curator.jobs.results(job)[0]
    result = unit["result"] or {}
    sizes = [_size(i[0].data if i else None) for i in curator.tag("images")]

    assert kind["new"] == case.get("new", 0), (kind, result)
    assert sizes == case["sizes"], (sizes, result)
    if case.get("new"):
        [change] = run["changes"]
        assert (
            change["source"]
            .lower()
            .replace(" ", "")
            .startswith({"caa": "cover", "fanart": "fanart"}[case["source"]])
        )
        assert unit["error"] is None and result["state"] == "applied"
        assert kind["said"] == [] and kind["failed"] == []
        # What Find a cover offers has one too.
        assert any(s[0] == 200 and s[1]["candidates"] for s in single.values()), single
    else:
        says = result["says"]["state"]
        assert says == case["says"], result
        assert case.get("words", "") in result["reason"] + json.dumps(kind["said"]), result
        assert unit["error"] is None and result["state"] in ("nothing", "not edited")
        # The album's own cover, larger than the source's, says so and is not "the same".
        large = bool(case.get("larger"))
        assert (kind["same"], kind["larger"], [g["state"] for g in kind["said"]]) == (
            (0 if large else 1, int(large), []) if says == "same" else (0, 0, [says])
        ), kind
        if says == "away":
            assert kind["failed"] == [], kind
            assert result["code"] == "service"
        else:
            assert result["code"] == "none"
    # What the single search says of a picture that couldn't be read is not "nothing".
    if name.startswith("21"):
        assert single["caa"][1].get("unread") == 1, single


async def test_a_picture_looked_at_is_the_one_written(made: Made, tmp_path: Path) -> None:
    """The service gives the picture once, and refuses it as it is asked for again."""
    album(tmp_path / "music", "Tide", "Tide", TIDE)
    tell(**FRESH)
    curator = await made()
    await curator.identified("Tide")
    tell(**{**FRESH, "covers": {RELEASE: [1, 1000]}})
    forget()
    job = await curator.run("covers", "Tide", refresh=False)
    assert curator.result(job)["state"] == "applied"
    pictures = [line for line in seen() if "/1-" in line or "front-" in line]
    assert len(pictures) == 1, pictures
    assert [_size(i[0].data) for i in curator.tag("images")] == [1000, 1000]


async def test_a_release_with_art_of_1000_px_takes_no_more_requests(
    made: Made, tmp_path: Path
) -> None:
    album(tmp_path / "music", "Tide", "Tide", TIDE)
    tell(**FRESH)
    curator = await made()
    await curator.identified("Tide")
    tell(**{**FRESH, "covers": {RELEASE: [1, 1000]}})
    forget()
    await curator.run("covers", "Tide")
    # Before: the list, then the picture to look at, then the picture to write.
    assert len([line for line in seen() if "coverartarchive" in line]) <= 3, seen()
    assert not [line for line in seen() if "release-group" in line], seen()


async def test_a_cover_the_rules_refuse_isnt_written_in_library_either(
    made: Made, tmp_path: Path
) -> None:
    """Library's plain Covers: nothing is written, and it says nothing was, with why."""
    album(tmp_path / "music", "Tide", "Tide", TIDE)
    tell(**FRESH)
    curator = await made()
    await curator.identified("Tide")
    tell(**{**FRESH, "covers": {RELEASE: [1, 1000, 900]}})
    job = await curator.run("covers", "Tide", refresh=False)
    result = curator.result(job)
    assert result["state"] == "nothing"
    assert "1,000 × 900 px, not square" in result["reason"]
    assert [i for i in curator.tag("images") if i] == []


async def test_a_busy_service_is_said_so_in_library_too(made: Made, tmp_path: Path) -> None:
    album(tmp_path / "music", "Tide", "Tide", TIDE)
    tell(**FRESH)
    curator = await made()
    await curator.identified("Tide")
    tell(**{**FRESH, "covers": {RELEASE: [1, 900]}, "fail": [["coverartarchive", 503, 0]]})
    forget()
    job = await curator.run("covers", "Tide", refresh=False)
    result = curator.result(job)
    assert (
        result["code"] == "service"
        and "Cover Art Archive was busy. Ask again later." in result["reason"]
    )
    # Asked once more, no more.
    assert len([line for line in asked() if "release" in line]) == 2, asked()


async def test_only_some_albums_of_a_folder_got_one_and_it_says_so(
    made: Made, tmp_path: Path
) -> None:
    root = tmp_path / "music"
    album(root, "Both", "Tide", TIDE)
    album(root, "Both", "Ebb", ["Shore", "Sand"], first=3)
    tell(**{**FRESH, "covers": {ident("Tide"): [1, 900]}, "groups": {ident("Ebb group"): [2, 900]}})
    curator = await made()
    forget()
    job = await curator.run("covers", "Both", refresh=False)
    result = curator.result(job, "Both")
    assert result["state"] == "applied" and result["covered"] == 2, result


async def test_ask_these_again_asks_the_albums_that_couldnt_be_asked(
    made: Made, tmp_path: Path
) -> None:
    album(tmp_path / "music", "Tide", "Tide", TIDE)
    tell(**FRESH)
    curator = await made()
    await curator.identified("Tide")
    tell(**{**FRESH, "covers": {RELEASE: [1, 900]}, "fail": [["coverartarchive", 503, 0]]})
    first = (
        await curator.post(
            "/api/libraries/1/refresh", {"of": "all", "kinds": ["covers"], "mine": False}
        )
    )["group"]
    await curator.idle()
    shown = await (await curator.client.get(f"/api/libraries/1/refresh/{first}")).json()
    [said] = shown["kinds"][0]["said"]
    assert said["state"] == "away" and said["n"] == 1 and said["albums"][0]["folder"] == "Tide"
    assert "Cover Art Archive was busy. Ask again later." in said["why"]
    tell(**{**FRESH, "covers": {RELEASE: [1, 900]}})
    again = (await curator.post(f"/api/libraries/1/refresh/{first}/again", {}))["group"]
    await curator.idle()
    run = await (await curator.client.get(f"/api/libraries/1/refresh/{again}")).json()
    assert run["kinds"][0]["new"] == 1 and again != first
    assert [_size(i[0].data) for i in curator.tag("images")] == [900, 900]


async def test_an_album_of_disc_folders_shows_the_cover_file_of_its_own_folder(
    made: Made, tmp_path: Path
) -> None:
    """The refresh writes the cover file into the album's own folder; the page shows that one
    and not an older one in a disc's folder."""
    import io

    from PIL import Image as Picture

    root = tmp_path / "music"
    album(root, "Pair/CD1", "Pair", ["One", "Two"], cover=shot(1, 300))
    album(root, "Pair/CD2", "Pair", ["Three", "Four"], cover=shot(1, 300))
    for disc in (1, 2):
        for f in (root / f"Pair/CD{disc}").glob("0*"):
            m = MediaFile(str(f))
            m.disc, m.disctotal = disc, 2
            m.save()
    tell(**{**FRESH, "covers": {ident("Pair"): [1, 900]}})
    curator = await made()
    await curator.run("covers", "Pair")
    got = await curator.client.get("/api/libraries/1/album/cover", params={"folder": "Pair"})
    assert Picture.open(io.BytesIO(await got.read())).size == (900, 900)


async def test_a_cover_that_is_gone_as_it_is_written_is_nothing_not_applied(
    made: Made, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The picture looked at wasn't kept, and the service no longer has it: nothing is written,
    and the run does not count the album among those it wrote."""
    monkeypatch.setenv("COVERS_FORGET_STAGED", "1")
    album(tmp_path / "music", "Tide", "Tide", TIDE)
    tell(**FRESH)
    curator = await made()
    await curator.identified("Tide")
    tell(**{**FRESH, "covers": {RELEASE: [1, 900]}, "gone_second": True})
    forget()
    group = (
        await curator.post(
            "/api/libraries/1/refresh", {"of": "all", "kinds": ["covers"], "mine": False}
        )
    )["group"]
    await curator.idle()
    run = await (await curator.client.get(f"/api/libraries/1/refresh/{group}")).json()
    kind = run["kinds"][0]
    assert kind["new"] == 0 and run["changes"] == []
    assert [g["state"] for g in kind["said"]] == ["unused"]
    assert "no such cover any more" in kind["said"][0]["why"]
    assert [i for i in curator.tag("images") if i] == []
