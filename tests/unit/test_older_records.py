# SPDX-License-Identifier: GPL-3.0-or-later
"""What an earlier release kept of a mixed folder is read by this one as far as it goes: a list
of tracks or a version without what is read of it now is taken as not known, never a crash."""

from typing import Any

import pytest
from test_piles import album, rows

from gexis_curator import laid
from gexis_curator.piles import summed

TRACKS = 12


def listed(n: int, fields: tuple[str, ...]) -> list[dict[str, Any]]:
    """The tracks of a release, as far as the release kept them (recordings as the files have)."""
    return [
        {
            "track": t,
            **{
                k: v
                for k, v in {
                    "disc": 1,
                    "title": f"Song {t}",
                    "artist": "Duo",
                    "recording": f"rec{t - 1}",
                    "length": 200.0,
                }.items()
                if k in fields
            },
        }
        for t in range(1, n + 1)
    ]


def kept_by(release: int) -> dict[str, Any]:
    """A folder of 8 songs of a 12 track album, as the release (27 to 38) kept it."""
    found = album(TRACKS, 8)
    [key] = found["albums"]
    first = found["albums"][key]["first"]
    for song in found["files"].values():
        song.pop("against", None)
    if release == 36:
        found["lists"] = {first: listed(TRACKS, ("disc", "title", "artist"))}
    if release == 37:
        # Versions, their tracks without lengths.
        rows_ = [
            {
                "release": first,
                **{k: found["albums"][key]["releases"][first][k] for k in laid._ABOUT},
                "tracks": listed(TRACKS, ("disc", "title", "artist", "recording")),
            }
        ]
        version = laid.versions(rows_)
        for v in version:
            for t in v["tracks"]:
                t.pop("length", None)
        found["versions"] = {key: {"album": {"title": "T", "artist": "Duo"}, "versions": version}}
    if release == 38:
        found["lists"] = {first: listed(TRACKS, ("disc", "title", "artist", "recording", "length"))}
    return found


@pytest.mark.parametrize("release", range(27, 39))
def test_what_each_release_kept_is_read(release: int) -> None:
    found = kept_by(release)
    [row] = summed(found, rows(found))["piles"]
    assert (row["has"], row["of"]) == (8, TRACKS)
    [key] = found["albums"]
    first = found["albums"][key]["first"]
    lacks = laid.missing_of(found, key, first, {(1, n) for n in range(1, 9)})
    assert lacks is None or len(lacks) == 4


@pytest.mark.parametrize(
    "spoilt",
    [
        {"lists": {"r-one": []}},
        {"lists": {"r-one": [None]}},
        {"lists": {"r-one": [{"disc": 1}]}},
        {"lists": {"r-one": "x"}},
        {"lists": None},
        {"versions": {"g-one": {}}},
        {"versions": {"g-one": {"album": {}, "versions": [{"id": "r-one"}]}}},
        {"versions": {"g-one": {"album": {}, "versions": [None]}}},
        {"versions": {"g-one": None}},
    ],
)
def test_a_record_that_lacks_what_is_read_is_not_known(spoilt: dict[str, Any]) -> None:
    found = {**album(TRACKS, 8), **spoilt}
    assert laid.known(found, "g-one") is None
    assert laid.missing_of(found, "g-one", "r-one", set()) is None
    [row] = summed(found, rows(found))["piles"]
    assert row["has"] == 8
