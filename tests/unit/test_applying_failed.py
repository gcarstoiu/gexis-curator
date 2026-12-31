# SPDX-License-Identifier: GPL-3.0-or-later
"""What an album that failed part way says of what was put back."""

from types import SimpleNamespace
from typing import Any

import pytest

from gexis_curator import applying
from gexis_curator.undo import AGAIN


def failed_with(monkeypatch: pytest.MonkeyPatch, results: list[dict[str, Any]]) -> dict[str, Any]:
    monkeypatch.setattr(applying, "undo_records", lambda *a, **k: results)
    album = SimpleNamespace(
        around=SimpleNamespace(take=lambda: None),
        done=[],
        images=[],
        slots=SimpleNamespace(call=lambda *a, **k: None),
        roots=None,
    )
    monkeypatch.setattr(applying, "_starting", lambda slots: None)
    monkeypatch.setattr(applying, "_across", lambda slots: None)
    return applying._failed(album, OSError("boom"))  # type: ignore[arg-type]


def test_files_left_are_said(monkeypatch: pytest.MonkeyPatch) -> None:
    out = failed_with(monkeypatch, [{"id": 1, "outcome": AGAIN, "note": "x"}])
    assert "Some files couldn’t be put back." in out["reason"]
    assert out["part"] is True


def test_a_folder_that_stays_is_no_file_left(monkeypatch: pytest.MonkeyPatch) -> None:
    results = [
        {"id": 1, "outcome": "undone", "note": ""},
        {"id": 2, "outcome": AGAIN, "note": "", "folder": True},
    ]
    out = failed_with(monkeypatch, results)
    assert "files" not in out["reason"]
    assert "What was written was put back." in out["reason"]


def test_all_put_back(monkeypatch: pytest.MonkeyPatch) -> None:
    out = failed_with(monkeypatch, [{"id": 1, "outcome": "undone", "note": ""}])
    assert "What was written was put back." in out["reason"]
    assert "part" not in out
