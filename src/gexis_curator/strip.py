# SPDX-License-Identifier: GPL-3.0-or-later
"""The picture a notification carries: a strip of up to six covers of the job's albums,
the last cell saying how many more there are.

It is drawn in a worker of its own (notify.py), never in the service: covers are files
from anywhere, and one that breaks its decoder ends that worker, not the message. Only
the covers the curator has are read, a folder's cover file or else the one embedded in
its files; no outside service is asked.
"""

from __future__ import annotations

import io
import logging
import time
import warnings
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont, ImageOps

from .albums import embedded
from .slots import SlotClient

log = logging.getLogger(__name__)

CELLS = 6
# The strip's width at most, and one cover's side at most, in pixels.
WIDTH = 1200
SIDE = 480
GAP = 4
# Covers tried for a strip, as one may be gone or refused; and the seconds given to them.
TRIED = 12
SECONDS = 10.0
# The formats covers come in. Every other decoder is left out, as a file's name says
# nothing of what it holds.
FORMATS = ("JPEG", "PNG", "WEBP", "GIF")
# A cover larger than this, as a file or as pixels, is refused before it is decoded.
BYTES = 32 * 1024 * 1024
LONGEST = 12_000
PIXELS = 40_000_000

GROUND = (16, 24, 32)
MORE = (34, 48, 60)
INK = (219, 227, 233)

# Pillow's own guard, at the same limit: it warns above it, and the warning is a refusal.
Image.MAX_IMAGE_PIXELS = PIXELS


class Refused(Exception):
    """A cover that isn't decoded: too large, or not a picture of a known format."""


def upright(image: Image.Image) -> None:
    """A photo turned as its camera's note says: taken with the phone held upright, it lies on
    its side in the file. As it is where the note can't be read."""
    image.load()  # a picture that is broken itself is no matter of its note
    try:
        ImageOps.exif_transpose(image, in_place=True)
    except Exception as error:
        log.debug("A picture's camera note wasn't read: %s", type(error).__name__)


def square(data: bytes, side: int = SIDE) -> Image.Image:
    """A cover's middle square, `side` pixels wide, the right way up."""
    if len(data) > BYTES:
        raise Refused("too large a file")
    with warnings.catch_warnings():
        # A picture's camera notes may be cut short: which way up it is is all that is used.
        warnings.simplefilter("ignore", UserWarning)
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        with Image.open(io.BytesIO(data), formats=FORMATS) as image:
            wide, high = image.size
            if not (0 < wide <= LONGEST and 0 < high <= LONGEST and wide * high <= PIXELS):
                raise Refused("too many pixels")
            # A JPEG is decoded at a half, a quarter or an eighth of its size; a no-op for
            # the other formats.
            image.draft("RGB", (side, side))
            upright(image)
            mode = "RGBA" if image.has_transparency_data else "RGB"
            whole = image if image.mode == mode else image.convert(mode)
            small = ImageOps.fit(whole, (side, side))
    if small.mode == "RGB":
        return small
    flat = Image.new("RGB", small.size, GROUND)
    flat.paste(small, mask=small.getchannel("A"))
    return flat


def _candidates(cover: Mapping[str, Any]) -> list[Any]:
    """Where an album's cover may be read from, in turn: its cover file, else its files."""
    folder = Path(cover["folder"])
    name = cover.get("file")

    def from_file() -> bytes | None:
        path = folder / str(name)
        if not path.is_file() or path.stat().st_size > BYTES:
            return None
        return path.read_bytes()

    def from_tags() -> bytes | None:
        found = embedded(folder)
        return found[0] if found else None

    return [*([from_file] if name else []), from_tags]


def _cover(cover: Mapping[str, Any]) -> Image.Image | None:
    for read in _candidates(cover):
        try:
            data = read()
            if data is not None:
                return square(data)
        except Exception as error:  # whatever a file holds, only its cover is left out
            log.info("A cover was left out of a notification: %s", type(error).__name__)
    return None


def compose(squares: Sequence[Image.Image], total: int) -> bytes:
    """The covers side by side as a JPEG, with a last cell for the albums not shown."""
    left = total - len(squares)
    if left > 0:
        squares = squares[: CELLS - 1]
        left = total - len(squares)
    cells = len(squares) + (1 if left > 0 else 0)
    side = min(SIDE, (WIDTH - GAP * (cells - 1)) // cells)
    strip = Image.new("RGB", (cells * side + GAP * (cells - 1), side), GROUND)
    for n, cover in enumerate(squares):
        strip.paste(cover.resize((side, side)), (n * (side + GAP), 0))
    if left > 0:
        at = len(squares) * (side + GAP)
        draw = ImageDraw.Draw(strip)
        draw.rectangle((at, 0, at + side, side), fill=MORE)
        said, size = f"+{left:,}", side * 0.34
        font = ImageFont.load_default(size)
        wide = draw.textlength(said, font=font)
        if wide > side * 0.8:
            font = ImageFont.load_default(size * side * 0.8 / wide)
        draw.text((at + side / 2, side / 2), said, fill=INK, font=font, anchor="mm")
    out = io.BytesIO()
    strip.save(out, "JPEG", quality=85, optimize=True)
    return out.getvalue()


def draw(_subject: str, params: Mapping[str, Any], _slots: SlotClient) -> dict[str, Any]:
    """The strip for a message about `total` albums, from the first covers that can be
    read; no picture when none can."""
    total = int(params["total"])
    wanted = min(CELLS, total)
    until = time.monotonic() + SECONDS
    squares: list[Image.Image] = []
    for cover in params["covers"][:TRIED]:
        if len(squares) == wanted or time.monotonic() > until:
            break
        found = _cover(cover)
        if found is not None:
            squares.append(found)
    return {"picture": compose(squares, total) if squares else None}
