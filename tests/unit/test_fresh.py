# SPDX-License-Identifier: GPL-3.0-or-later
"""What refreshes came to, where it can't be kept (decision 0131)."""

import logging
from pathlib import Path

import pytest

from gexis_curator import fresh


@pytest.mark.parametrize("there", ["a file", "shut", "damaged"])
def test_results_that_cant_be_kept_are_there_until_it_stops(
    tmp_path: Path, there: str, caplog: pytest.LogCaptureFixture
) -> None:
    folder = tmp_path / "refresh"
    if there == "a file":
        folder.write_text("")
    else:
        folder.mkdir()
        (folder / "fresh.db").write_text("no database" * 100)
        folder.chmod(0 if there == "shut" else 0o700)
    with caplog.at_level(logging.WARNING):
        store = fresh.Store(folder)
    folder.chmod(0o700)
    assert "can't be kept" in caplog.text
    store.keep_run("a" * 12, 1, {"of": "all"})
    assert store.run("a" * 12) == (1, {"of": "all"})
    store.tidy()


def _picture(seed: int, size: int) -> bytes:
    import io
    import random

    from PIL import Image

    rolled = random.Random(seed)
    small = Image.new("L", (9, 9))
    small.putdata([rolled.randrange(256) for _ in range(81)])
    out = io.BytesIO()
    small.resize((size, size)).convert("RGB").save(out, "JPEG", quality=90)
    return out.getvalue()


@pytest.mark.parametrize(
    ("there", "new", "kind"),
    [
        (None, (1, 600), "unlike"),
        ((1, 600), (2, 600), "unlike"),
        ((1, 600), (2, 900), "unlike"),
        ((1, 600), (1, 600), "same"),
        ((1, 600), (1, 640), "same"),  # larger, but not by a fifth
        ((1, 600), (1, 800), "larger"),
        ((1, 800), (1, 600), "smaller"),  # shows the same, with fewer pixels
        ((1, 800), (2, 600), "smaller"),
        ((1, 800), None, "smaller"),  # can't be read
    ],
)
def test_a_picture_found_is_one_of_four_beside_the_one_there(
    there: tuple[int, int] | None, new: tuple[int, int] | None, kind: str
) -> None:
    old = _picture(*there) if there else None
    found = _picture(*new) if new else b"not a picture"
    assert fresh.compare(old, found) == kind
    assert fresh.takes_its_place(old, found) == (kind in ("unlike", "larger"))
