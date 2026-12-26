# SPDX-License-Identifier: GPL-3.0-or-later
"""Pictures from anywhere (decision 0112): what is asked, what comes back, and what is never
connected to."""

import io
import socket
from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from aiohttp import ClientSession, web
from aiohttp.abc import AbstractResolver, ResolveResult
from aiohttp.test_utils import TestServer
from PIL import Image

from gexis_curator import pictures
from gexis_curator.art import names_in
from gexis_curator.outside import PublicOnly
from gexis_curator.pictures import _found, as_jpeg, public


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


def test_the_names_a_compound_one_is_made_of() -> None:
    assert names_in("Orla Vance & The Tin Roof Choir") == ["Orla Vance", "The Tin Roof Choir"]
    assert names_in("Marram feat. Orla Vance, Kite") == ["Marram", "Orla Vance", "Kite"]
    assert names_in("Marram / Kite vs. Low Tide") == ["Marram", "Kite", "Low Tide"]
    for one in ("Marram", "Alexander Withers", "AB/CD", "Sandy Andover"):
        assert names_in(one) == []
