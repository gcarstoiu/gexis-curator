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
