# SPDX-License-Identifier: GPL-3.0-or-later
"""A cover with more notes before its picture than the start of the file holds is a cover."""

import io
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from PIL import Image

from gexis_curator import art
from gexis_curator.applying import dimensions


def jpeg(side: int, more: int = 0) -> bytes:
    """A JPEG, with so many bytes of notes before its picture: Photoshop keeps every document an
    image was ever made of in it (photoshop:DocumentAncestors), megabytes for some."""
    out = io.BytesIO()
    Image.effect_noise((side, side), 90).convert("RGB").save(out, "JPEG", quality=95)
    data, notes = out.getvalue(), b""
    while more > 0:
        size = min(more, 65000)
        notes += b"\xff\xed" + (size + 2).to_bytes(2, "big") + b"8" * size
        more -= size
    return data[:2] + notes + data[2:]


def test_a_picture_in_the_album_is_offered(tmp_path: Path) -> None:
    """Find a cover, In the album."""
    data = jpeg(600, 300_000)
    assert dimensions(data) == (600, 600)
    (tmp_path / "Old").mkdir()
    (tmp_path / "Old" / "cover.jpg").write_bytes(data)
    found: list[dict[str, Any]] = art._here(tmp_path, [], {"folder": "Old", "cover": "cover.jpg"})
    assert [f["name"] for f in found] == ["cover.jpg"]


def test_an_uploaded_cover_can_be_used(tmp_path: Path) -> None:
    """Edit, or Find a cover, Upload: taken as it is uploaded (dimensions of all of it), then
    "that uploaded picture isn't there any more. Upload it again.", for ever."""
    from gexis_curator import editing

    name = "0" * 64 + ".jpg"
    (tmp_path / name).write_bytes(jpeg(600, 300_000))

    request = SimpleNamespace(app={editing.UPLOADS_KEY: tmp_path})
    assert editing._cover(request, {"upload": name}) == (True, str(tmp_path / name))  # type: ignore[arg-type]


def test_a_folder_offers_it(tmp_path: Path) -> None:
    from gexis_curator import folders

    (tmp_path / "cover.jpg").write_bytes(jpeg(600, 300_000))
    found = folders._image(tmp_path / "cover.jpg")
    assert found is not None and (found["width"], found["height"]) == (600, 600)
