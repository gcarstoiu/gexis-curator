# SPDX-License-Identifier: GPL-3.0-or-later
"""Pictures from anywhere (decision 0112): what is asked, what comes back, and what is never
connected to."""

import asyncio
import io
import socket
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import ClientSession, web
from aiohttp.abc import AbstractResolver, ResolveResult
from aiohttp.test_utils import TestServer
from PIL import Image

from gexis_curator import pictures
from gexis_curator.art import ArtService, names_in
from gexis_curator.outside import PublicOnly, new_open_client
from gexis_curator.pictures import _found, as_jpeg, public
from gexis_curator.strip import square


def test_what_a_search_gives_of_each() -> None:
    found = _found("//x.example/a.jpg", "/proxy?a", "https://www.y.example/p", "2088 x 1616")
    assert found is not None
    assert (found.full, found.small, found.site) == (
        "https://x.example/a.jpg",
        "https://x.example/a.jpg",
        "y.example",
    )
    assert (found.width, found.height) == (2088, 1616)
    assert _found("data:image/png;base64,AA", "", "", "") is None
    assert _found(None, None, None, None) is None


@pytest.mark.parametrize(
    ("url", "may"),
    [
        ("https://pictures.example/a.jpg", True),
        ("http://93.184.215.14/a.jpg", True),
        ("http://192.168.1.10/a.jpg", False),
        ("http://127.0.0.1:8484/api/keys", False),
        ("http://169.254.169.254/latest", False),
        ("http://[::1]/a.jpg", False),
        ("http://searxng:8080/a.jpg", False),
        ("file:///etc/passwd", False),
        # Written with other digits, which the client reads as these.
        ("http://\uff11\uff12\uff17.0.0.1/a.jpg", False),
        ("http://127\u30020\u30020\u30021/a.jpg", False),
        ("http://127.1/a.jpg", False),
        ("http://[::ffff:10.0.0.5]/a.jpg", False),
        ("http://[2606:4700::1111]/a.jpg", True),
        ("http://\uff19\uff13.184.215.14/a.jpg", True),
        ("http://[a.jpg", False),
    ],
)
def test_only_public_addresses_are_fetched(url: str, may: bool) -> None:
    assert public(url) is may


async def test_a_name_that_points_home_isnt_connected_to() -> None:
    class Said(AbstractResolver):
        async def resolve(
            self, host: str, port: int = 0, family: socket.AddressFamily = socket.AF_INET
        ) -> list[ResolveResult]:
            hosts = {"both.example": ["10.0.0.5", "93.184.215.14"], "home.example": ["10.0.0.5"]}
            return [
                ResolveResult(hostname=host, host=at, port=port, family=family, proto=0, flags=0)
                for at in hosts[host]
            ]

        async def close(self) -> None:
            pass

    resolver = PublicOnly(Said())
    assert [at["host"] for at in await resolver.resolve("both.example")] == ["93.184.215.14"]
    with pytest.raises(OSError, match="no public address"):
        await resolver.resolve("home.example")


@pytest.mark.parametrize("host", ["127.0.0.1", "\uff11\uff12\uff17.0.0.1", "127.1", "[::1]"])
async def test_a_number_at_home_isnt_connected_to(
    aiohttp_server: Callable[..., Awaitable[TestServer]], host: str
) -> None:
    """Whatever let it through: it is looked at again as it is connected to."""
    asked = []

    async def device(request: web.Request) -> web.Response:
        asked.append(request.path)
        return web.Response(body=b"picture")

    app = web.Application()
    app.router.add_get("/{any}", device)
    server = await aiohttp_server(app)
    async with new_open_client() as client:
        url = f"http://{host}:{server.port}/reboot"
        assert await pictures.fetched(client, url, anywhere=True) is None
        with pytest.raises(pictures.NotPublic):
            await pictures.fetched(client, url)
    assert asked == []


async def test_a_redirect_home_isnt_followed(
    aiohttp_server: Callable[..., Awaitable[TestServer]], monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = []

    async def away(request: web.Request) -> web.Response:
        asked.append(request.path)
        raise web.HTTPFound("http://192.168.1.10/a.jpg" if request.path == "/home" else "/b.jpg")

    async def picture(_request: web.Request) -> web.Response:
        return web.Response(body=b"picture")

    app = web.Application()
    app.router.add_get("/b.jpg", picture)
    app.router.add_get("/{any}", away)
    server = await aiohttp_server(app)
    monkeypatch.setattr(pictures, "public", lambda url: "127.0.0.1" in url or public(url))
    async with ClientSession() as client:
        at = f"http://127.0.0.1:{server.port}"
        assert await pictures.fetched(client, f"{at}/elsewhere") == b"picture"
        with pytest.raises(pictures.NotPublic):
            await pictures.fetched(client, f"{at}/home")
    assert asked == ["/elsewhere", "/home"]


def drawn(mode: str, kind: str, **more: Any) -> bytes:
    out = io.BytesIO()
    Image.new(mode, (60, 40), (200, 10, 10, 0) if mode == "RGBA" else None).save(out, kind, **more)
    return out.getvalue()


def test_whatever_comes_is_made_a_jpeg() -> None:
    same = drawn("RGB", "JPEG")
    assert as_jpeg(same) == (same, 60, 40)
    for data in (drawn("RGBA", "PNG"), drawn("RGB", "WEBP"), drawn("CMYK", "JPEG")):
        made = as_jpeg(data)
        assert made is not None and made[1:] == (60, 40)
        with Image.open(io.BytesIO(made[0])) as image:
            assert (image.format, image.mode) == ("JPEG", "RGB")
    # What is seen through is on white, not on black.
    made = as_jpeg(drawn("RGBA", "PNG"))
    assert made is not None
    pixel = Image.open(io.BytesIO(made[0])).getpixel((5, 5))
    assert isinstance(pixel, tuple) and min(pixel) > 250
    for data in (b"", b"<html>", same[:40], b"\x89PNG\r\n\x1a\n" + b"\0" * 60):
        assert as_jpeg(data) is None


def lying(kind: str, turned: int = 6) -> bytes:
    """A photo taken with the phone upright, red above and blue below, as it is in the file."""
    seen = Image.new("RGB", (300, 400), (200, 30, 30))
    seen.paste((30, 30, 200), (0, 200, 300, 400))
    exif, out = Image.Exif(), io.BytesIO()
    exif[0x0112] = turned
    file = seen.transpose(Image.Transpose.ROTATE_90)
    more: dict[str, Any] = {"save_all": True, "append_images": [file]} if kind == "MPO" else {}
    file.save(out, kind, exif=exif, **more)
    return out.getvalue()


def colours(image: Image.Image) -> tuple[bool, bool]:
    """Whether it is red above and blue below."""
    wide, high = image.size
    top, foot = (image.convert("RGB").getpixel((wide // 2, y)) for y in (8, high - 8))
    assert isinstance(top, tuple) and isinstance(foot, tuple)
    return top[0] > top[2], foot[2] > foot[0]


@pytest.mark.parametrize("kind", ["JPEG", "MPO", "WEBP", "PNG"])
def test_a_photo_is_turned_the_right_way_up(kind: str) -> None:
    assert colours(square(lying(kind), 100)) == (True, True)
    made = as_jpeg(lying(kind))
    assert made is not None
    if kind == "JPEG":
        assert made[0] == lying(kind)  # as it is, its note with it
        return
    with Image.open(io.BytesIO(made[0])) as image:
        assert (image.size, made[1:], colours(image)) == ((300, 400), (300, 400), (True, True))


def test_a_picture_with_a_broken_note_stays_as_it_is() -> None:
    out = io.BytesIO()
    Image.new("RGB", (60, 40)).save(out, "PNG", exif=b"Exif\0\0MM\0*\0\0\0\x08\0\x09\x01")
    made = as_jpeg(out.getvalue())
    assert made is not None and made[1:] == (60, 40)
    assert square(out.getvalue(), 20).size == (20, 20)


def test_a_preview_far_too_large_isnt_opened() -> None:
    assert as_jpeg(drawn("RGB", "WEBP"), 60 * 40) is not None
    assert as_jpeg(drawn("RGB", "WEBP"), 60 * 40 - 1) is None
    # A JPEG isn't opened whole, so it may be of any size.
    assert as_jpeg(drawn("RGB", "JPEG"), 1) is not None


async def test_two_pictures_are_opened_at_a_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now, most = 0, 0

    def opened(_data: bytes, _most: int | None) -> None:
        nonlocal now, most
        now += 1
        most = max(most, now)
        time.sleep(0.02)
        now -= 1

    monkeypatch.setattr("gexis_curator.art.as_jpeg", opened)
    service = ArtService(tmp_path)
    await asyncio.gather(*(service.as_jpeg(b"") for _ in range(12)))
    assert most == 2


def test_the_names_a_compound_one_is_made_of() -> None:
    assert names_in("Orla Vance & The Tin Roof Choir") == ["Orla Vance", "The Tin Roof Choir"]
    assert names_in("Marram feat. Orla Vance, Kite") == ["Marram", "Orla Vance", "Kite"]
    assert names_in("Marram / Kite vs. Low Tide") == ["Marram", "Kite", "Low Tide"]
    for one in ("Marram", "Alexander Withers", "AB/CD", "Sandy Andover"):
        assert names_in(one) == []
