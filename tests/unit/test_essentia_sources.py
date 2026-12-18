# SPDX-License-Identifier: GPL-3.0-or-later
"""The release's Essentia sources (tools/essentia_sources.py): a file whose checksum isn't
the one recorded is asked for again, as zlib.net twice served the build machine another
file (rc.11, rc.13 publish runs)."""

from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

TOOLS = Path(__file__).parents[2] / "tools"


def _tool() -> ModuleType:
    spec = importlib.util.spec_from_file_location("essentia_sources", TOOLS / "essentia_sources.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _Answer:
    def __init__(self, data: bytes, kind: str) -> None:
        self.data, self.headers = data, {"Content-Type": kind}

    def __enter__(self) -> _Answer:
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def read(self) -> bytes:
        return self.data


def test_a_wrong_file_is_asked_for_again(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    tool = _tool()
    right = b"the source itself"
    answers = [_Answer(b"<html>busy</html>", "text/html"), _Answer(right, "application/gzip")]
    monkeypatch.setattr(tool.urllib.request, "urlopen", lambda *_a, **_k: answers.pop(0))
    sha = hashlib.sha256(right).hexdigest()
    assert tool.fetched("x.tar.gz", "https://example.org/x.tar.gz", sha, pause=0) == right
    said = capsys.readouterr().err
    assert "try 1 of 3 came as 17 bytes of text/html, starting b'<html>busy</html" in said


def test_it_gives_up_after_three_tries(monkeypatch: pytest.MonkeyPatch) -> None:
    tool = _tool()
    asked: list[Any] = []

    def wrong(*_a: Any, **_k: Any) -> _Answer:
        asked.append(1)
        return _Answer(b"not it", "text/plain")

    monkeypatch.setattr(tool.urllib.request, "urlopen", wrong)
    assert tool.fetched("x.tar.gz", "https://example.org/x.tar.gz", "0" * 64, pause=0) is None
    assert len(asked) == 3
