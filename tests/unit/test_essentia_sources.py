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
    assert "try 1 of 3, https://example.org/x.tar.gz, came as 17 bytes of text/html" in said


def test_it_gives_up_after_three_tries(monkeypatch: pytest.MonkeyPatch) -> None:
    tool = _tool()
    asked: list[Any] = []

    def wrong(*_a: Any, **_k: Any) -> _Answer:
        asked.append(1)
        return _Answer(b"not it", "text/plain")

    monkeypatch.setattr(tool.urllib.request, "urlopen", wrong)
    assert tool.fetched("x.tar.gz", "https://example.org/x.tar.gz", "0" * 64, pause=0) is None
    assert len(asked) == 3


def test_a_file_with_a_second_address_comes_from_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """zlib.net sent rc.22's publish a web page three times in a row; a site that doesn't
    answer at all is passed over too."""
    tool = _tool()
    right = b"zlib itself"
    sha = hashlib.sha256(right).hexdigest()
    asked: list[str] = []
    for first in (_Answer(b"<!DOCTYPE html>", "text/html"), OSError("no answer")):

        def answer(request: Any, first: Any = first, **_k: Any) -> _Answer:
            asked.append(request.full_url)
            if "zlib.net/fossils" not in request.full_url:
                return _Answer(right, "application/gzip")
            if isinstance(first, OSError):
                raise first
            return first  # type: ignore[no-any-return]

        monkeypatch.setattr(tool.urllib.request, "urlopen", answer)
        name, url, _ = next(s for s in tool.SOURCES if s[0].startswith("zlib-"))
        assert tool.fetched(name, url, sha, pause=0) == right
    assert asked == [url, tool.ALSO[name]] * 2
    # Every second address is for a file there is, and held to its checksum.
    assert set(tool.ALSO) <= {s[0] for s in tool.SOURCES}
