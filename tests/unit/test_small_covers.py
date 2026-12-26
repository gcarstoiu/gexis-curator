# SPDX-License-Identifier: GPL-3.0-or-later
"""The small covers lists show (decision 0096; rc.30 findings: they stayed blank just as an
action went through the albums)."""

import asyncio
import io
from collections.abc import Callable
from pathlib import Path

import pytest
from PIL import Image

from gexis_curator import covers as module
from gexis_curator.covers import Covers, Source


def picture(shade: int) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (400, 400), (shade, shade, shade)).save(out, "JPEG")
    return out.getvalue()


def of(shade: int, at: int = 5) -> Callable[[], Source | None]:
    return lambda: (picture(shade), at)


def shade_of(path: Path | None) -> int:
    assert path is not None
    with Image.open(path) as image:
        pixel = image.convert("RGB").getpixel((10, 10))
    assert isinstance(pixel, tuple)
    return round(pixel[0] / 10) * 10


async def test_the_last_one_is_shown_while_the_new_one_is_made(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(module, "SOON", 0.05)
    covers = Covers(tmp_path / "covers")
    first, now = await covers.small(1, "A", "v1", lambda: 5, of(50))
    assert shade_of(first) == 50 and now
    go = asyncio.Event()
    loop = asyncio.get_running_loop()

    def slow() -> Source | None:
        asyncio.run_coroutine_threadsafe(go.wait(), loop).result(5)
        return picture(200), 6

    last, now = await covers.small(1, "A", "v2", lambda: 6, slow)
    assert (last, now) == (first, False)
    # Asked for again meanwhile, it is made once; and shown once it is there.
    assert len(covers.coming) == 1
    await covers.small(1, "A", "v2", lambda: 6, slow)
    assert len(covers.coming) == 1
    go.set()
    await asyncio.gather(*covers.coming.values())
    new, now = await covers.small(1, "A", "v2", lambda: 6, slow)
    assert shade_of(new) == 200 and now and first is not None and not first.exists()
    # One quickly made is waited for.
    new, now = await covers.small(1, "A", "v3", lambda: 7, of(120))
    assert shade_of(new) == 120 and now
    await covers.stop()


async def test_a_changed_file_is_looked_at_behind_the_one_shown(tmp_path: Path) -> None:
    covers = Covers(tmp_path / "covers")
    first, _ = await covers.small(1, "A", "v", lambda: 5, of(50))
    covers.looked.clear()
    again, now = await covers.small(1, "A", "v", lambda: 9, of(90, 9))
    assert again == first and now and first is not None
    await asyncio.gather(*covers.tasks)
    assert first.is_file() and shade_of(first) == 90
    await covers.stop()


async def test_covers_are_made_ahead_two_at_a_time(tmp_path: Path) -> None:
    covers = Covers(tmp_path / "covers")
    for n in range(9):
        covers.ahead(1, f"A{n}", "v", lambda: 5, of(10 * n))
    assert covers.at_it == module.AHEAD and len(covers.later) == 9
    # One a list asks for doesn't wait behind the others.
    path, now = await covers.small(1, "A8", "v", lambda: 5, of(80))
    assert shade_of(path) == 80 and now
    while covers.tasks:
        await asyncio.sleep(0.01)
    assert len(list((tmp_path / "covers").glob("1-*.jpg"))) == 9 and covers.at_it == 0
    # One there already is only looked at: written into since, as after its cover was replaced.
    covers.ahead(1, "A1", "v", lambda: 8, of(150, 8))
    assert not covers.later
    await asyncio.gather(*covers.tasks)
    path, now = await covers.small(1, "A1", "v", lambda: 8, of(150, 8))
    assert shade_of(path) == 150 and now
    await covers.stop()
