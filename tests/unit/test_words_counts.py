# SPDX-License-Identifier: GPL-3.0-or-later
"""Words and counts across the screens: what the service says that the screens
repeat, and the screens' code where a text must not come back."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from gexis_curator import art, checks, tags

UI = Path(__file__).parents[2] / "ui" / "src"


class _Reply:
    def __init__(self, data: bytes) -> None:
        self.status, self.url = 200, "https://coverartarchive.org/x.jpg"
        self.content = self
        self._data = data

    async def __aenter__(self) -> _Reply:
        return self

    async def __aexit__(self, *_: Any) -> None:
        return None

    async def iter_chunked(self, _size: int):  # type: ignore[no-untyped-def]
        yield self._data


class _Client:
    def __init__(self, data: bytes) -> None:
        self.data = data

    def get(self, _url: str, **_: Any) -> _Reply:
        return _Reply(self.data)


def test_a_picture_that_cannot_be_used_is_counted_not_passed_over(tmp_path: Path) -> None:
    """A service that gives only a file that isn't a JPEG or PNG isn't said to have nothing."""
    service = art.ArtService(cache=tmp_path)
    wanted = [("https://coverartarchive.org/x.jpg", "front", "", None)]
    offered: Any = asyncio.run(art._offer(service, _Client(b"not a picture"), "caa", wanted))  # type: ignore[arg-type]
    assert list(offered) == []
    assert offered.refused == 1
    assert offered.unread == 0


def test_old_tags_have_a_plain_name_where_known() -> None:
    assert tags.plain_name("TXXX:YEAR") == "Year"
    assert tags.plain_name("COMM:iTunNORM:eng") == "iTunes volume setting"
    assert tags.plain_name("TXXX:SOMETHING ELSE") is None


def test_health_names_what_it_counts_for_covers() -> None:
    by_id = {c.section: c.title for c in checks.BUILT_IN}
    assert "every file" in by_id["artwork"]
    assert "without a front cover" not in by_id["artwork"]


def test_durations_are_said_one_way() -> None:
    """Every sheet that says how long something takes uses the one helper."""
    lasting = (UI / "lib" / "lasting.js").read_text()
    assert "less than a minute" in lasting
    for name in (
        "library/OneActionSheet",
        "library/RefreshSheet",
        "library/RunSheet",
        "shared/MatchSheet",
        "identify/HealthSheet",
    ):
        assert "lib/lasting.js" in (UI / "screens" / f"{name}.svelte").read_text(), name


def test_the_two_damaged_chips_are_not_one() -> None:
    page = (UI / "screens" / "Identify.svelte").read_text()
    assert page.count("['damaged', 'Damaged'") == 1
    assert "['damaged-tracks', 'Damaged'" in page


def test_every_id3_frame_clean_up_can_list_has_its_plain_name() -> None:
    """TSSE, TENC, TSRC and the rest were listed under their four letters."""
    import mutagen.id3

    # Not listed at all: what mediafile reads, binary frames, lyrics and the ones with a
    # description of their own, which have names only where the standards give one.
    skipped = {"TXXX", "WXXX", "COMM", "USLT", "SYLT", "APIC", "PRIV", "GEOB"}
    missing = [
        f
        for f in sorted(mutagen.id3.Frames)
        if f not in skipped and f.lower() not in tags.KNOWN and tags.plain_name(f) is None
    ]
    assert missing == []
    assert tags.plain_name("TSSE") == "Encoding software and settings"
    assert tags.plain_name("UFID:http://example.test") == "Unique file identifier"
    assert tags.plain_name("WOAR") == "Page of the artist"
    assert tags.plain_name("ENCODED-BY") == "Encoded by"
    assert tags.plain_name("©too") is None  # what mediafile reads is never listed as an old tag
    assert tags.plain_name("pgap") == "Gapless album"
    assert tags.plain_name("TXXX:SOMETHING ELSE") is None
