# SPDX-License-Identifier: GPL-3.0-or-later
"""An artist's refresh stopped half way: artist.nfo credits the pictures it was writing."""

from pathlib import Path

from gexis_curator import artists

STAGED = "a1b2c3"


def detail(**more: object) -> dict[str, object]:
    return {
        "name": "Band",
        "bio": {"text": "A band.", "source": "Wikipedia"},
        "picture": {"staged": f"{STAGED}.jpg", "author": "Someone", "licence": "CC0"},
        **more,
    }


def test_a_picture_a_cut_off_run_had_written_is_credited_by_the_biography(tmp_path: Path) -> None:
    (tmp_path / "artist.jpg").write_bytes(b"picture")
    cut = detail(meant=[{"name": "artist.jpg", "sha256": STAGED}])
    kept = artists._as_credited(tmp_path, cut, ["picture", "bio"], True, False)
    assert "picture" in kept
    assert "Someone" in artists.nfo(kept, "mbid")
    # A picture the user put there stays out of the credits, as before.
    own = artists._as_credited(tmp_path, detail(), ["picture", "bio"], True, False)
    assert "picture" not in own
