# SPDX-License-Identifier: GPL-3.0-or-later
"""The strip of covers a notification carries (strip.py), on made-up covers."""

import io
import shutil
import struct
import time
import zlib
from pathlib import Path
from typing import Any, cast

import pytest
from mediafile import Image as Embedded
from mediafile import ImageType, MediaFile
from PIL import Image, ImageOps, TiffImagePlugin

from gexis_curator import strip
from gexis_curator.slots import SlotClient

NONE = cast(SlotClient, None)
RED = (200, 40, 40)
SILENCE = Path(__file__).parents[1] / "fixtures" / "free" / "silence" / "silence.mp3"


def saved(kind: str, size: tuple[int, int] = (300, 300), mode: str = "RGB", **more: Any) -> bytes:
    colour: Any = {"RGB": RED, "RGBA": (*RED, 0), "P": 0, "L": 90, "CMYK": (0, 200, 200, 0)}[mode]
    out = io.BytesIO()
    Image.new(mode, size, colour).save(out, kind, **more)
    return out.getvalue()


def cover(folder: Path, data: bytes, name: str = "cover.jpg") -> dict[str, Any]:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(data)
    return {"folder": str(folder), "file": name}


def track(folder: Path, embedded: bytes | None = None) -> None:
    folder.mkdir()
    shutil.copyfile(SILENCE, folder / "01.mp3")
    if embedded:
        media = MediaFile(str(folder / "01.mp3"))
        media.images = [Embedded(data=embedded, desc="", type=ImageType.front)]
        media.save()


def drawn(covers: list[dict[str, Any]], total: int) -> Image.Image | None:
    data = strip.draw("covers", {"covers": covers, "total": total}, NONE)["picture"]
    if data is None:
        return None
    image = Image.open(io.BytesIO(data))
    assert image.format == "JPEG" and len(data) < 400_000
    return image


def cells(image: Image.Image) -> int:
    return round(image.width / image.height)


def png_saying(wide: int, high: int) -> bytes:
    """A PNG of a few bytes whose header says it is this large."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
        )

    head = struct.pack(">IIBBBBB", wide, high, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", head)
        + chunk(b"IDAT", zlib.compress(b"\0" * 100))
        + chunk(b"IEND", b"")
    )


@pytest.mark.parametrize(
    ("albums", "with_covers", "shown"),
    [(1, 1, 1), (3, 3, 3), (6, 6, 6), (7, 7, 6), (16, 12, 6), (3, 2, 3), (9, 1, 2)],
)
def test_up_to_six_cells(tmp_path: Path, albums: int, with_covers: int, shown: int) -> None:
    covers = [cover(tmp_path / str(n), saved("JPEG")) for n in range(with_covers)]
    image = drawn(covers, albums)
    assert image is not None and cells(image) == shown
    assert image.width <= strip.WIDTH and image.height <= strip.SIDE
    # The last cell is a count, not a cover, whenever an album isn't shown.
    corner = cast(tuple[int, int, int], image.getpixel((image.width - 5, 5)))
    assert (corner[0] > 150) == (albums == with_covers <= 6)


def test_every_kind_of_cover(tmp_path: Path) -> None:
    kinds = [
        saved("JPEG", mode="CMYK"),
        saved("PNG", mode="RGBA"),
        saved("PNG", mode="P"),
        saved("GIF", mode="L"),
        saved("WEBP", size=(900, 300)),
        saved("JPEG", size=(3000, 3000)),
    ]
    image = drawn([cover(tmp_path / str(n), data) for n, data in enumerate(kinds)], 6)
    assert image is not None and cells(image) == 6


def test_an_embedded_cover_when_there_is_no_cover_file(tmp_path: Path) -> None:
    track(tmp_path / "a", saved("JPEG"))
    image = drawn([{"folder": str(tmp_path / "a"), "file": None}], 1)
    assert image is not None and cells(image) == 1
    # And when the cover file is no picture.
    broken = cover(tmp_path / "a", b"not a picture")
    assert drawn([broken], 1) is not None


def test_no_cover_no_picture(tmp_path: Path) -> None:
    gone = {"folder": str(tmp_path / "gone"), "file": "cover.jpg"}
    assert drawn([], 3) is None and drawn([gone], 3) is None
    track(tmp_path / "bare")
    assert drawn([{"folder": str(tmp_path / "bare"), "file": None}], 1) is None


def test_only_the_named_formats_are_decoded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A TIFF named cover.jpg never reaches its decoder, whose crafted files can crash the
    process (GHSA-rr9w-vmjp-9cg9 is one)."""

    def never(*_args: Any, **_kwargs: Any) -> None:
        pytest.fail("the TIFF decoder was used")

    data = saved("TIFF")
    monkeypatch.setattr(TiffImagePlugin.TiffImageFile, "__init__", never)
    assert drawn([cover(tmp_path / "a", data)], 1) is None
    for kind in ("BMP", "ICO", "PPM", "JPEG2000"):
        assert drawn([cover(tmp_path / kind, saved(kind))], 1) is None


@pytest.mark.parametrize("size", [(60_000, 60_000), (12_001, 10), (6400, 6400), (9000, 9000)])
def test_a_cover_of_too_many_pixels_is_refused_before_it_is_decoded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, size: tuple[int, int]
) -> None:
    monkeypatch.setattr(Image.Image, "convert", lambda *_a, **_k: pytest.fail("decoded"))
    monkeypatch.setattr(Image.Image, "draft", lambda *_a, **_k: pytest.fail("decoded"))
    with pytest.raises(
        (strip.Refused, Image.DecompressionBombWarning, Image.DecompressionBombError)
    ):
        strip.square(png_saying(*size))
    assert drawn([cover(tmp_path / "a", png_saying(*size))], 1) is None


def test_pillow_s_warning_is_a_refusal(monkeypatch: pytest.MonkeyPatch) -> None:
    """Were the cap ours alone, a change of it could let Pillow's warning by unnoticed."""
    monkeypatch.setattr(strip, "PIXELS", 10**12)
    with pytest.raises(Image.DecompressionBombWarning):
        strip.square(png_saying(6400, 6400))


def test_a_file_too_large_is_not_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(strip, "BYTES", 1000)
    data = saved("JPEG", size=(900, 900))
    assert len(data) > 1000
    monkeypatch.setattr(Path, "read_bytes", lambda _p: pytest.fail("read"))
    assert drawn([cover(tmp_path / "a", data)], 1) is None
    with pytest.raises(strip.Refused):
        strip.square(data)


def test_a_jpeg_is_shrunk_while_it_is_decoded(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[int, int]] = []
    fit = ImageOps.fit

    def fitted(image: Image.Image, size: tuple[int, int]) -> Image.Image:
        seen.append(image.size)
        return fit(image, size)

    monkeypatch.setattr(ImageOps, "fit", fitted)
    strip.square(saved("JPEG", size=(4000, 4000)))
    assert seen == [(500, 500)]


def test_slow_covers_are_given_up(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    clock = iter([0.0, 1.0, 4.0, 11.0, 12.0])
    monkeypatch.setattr(time, "monotonic", lambda: next(clock))
    covers = [cover(tmp_path / str(n), saved("JPEG")) for n in range(5)]
    image = drawn(covers, 5)
    assert image is not None and cells(image) == 3  # two covers, and +3


def test_a_cut_off_cover_is_left_out(tmp_path: Path) -> None:
    data = saved("PNG", size=(500, 500), mode="RGB")
    good = cover(tmp_path / "good", saved("JPEG"))
    image = drawn([cover(tmp_path / "cut", data[: len(data) // 2]), good], 2)
    assert image is not None and cells(image) == 2  # the good one, and +1
