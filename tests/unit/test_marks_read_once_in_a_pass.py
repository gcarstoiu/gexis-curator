# SPDX-License-Identifier: GPL-3.0-or-later
"""A pass over many folders (the list after a change, a press on all of them) reads the
damage marks of the library once, not once for each folder."""

from types import SimpleNamespace
from typing import Any

from gexis_curator.loose_rows import LooseBook, _Library


def counting(reads: list[int]) -> LooseBook:
    marks = SimpleNamespace(of=lambda _name: frozenset())

    def read(library: int) -> Any:
        reads.append(library)
        return marks

    given: Any = {"proposals": None, "libraries": None, "jobs": None, "limits": None}
    return LooseBook(**given, places=lambda _n: {}, marks=read)


def test_a_pass_reads_the_marks_once() -> None:
    reads: list[int] = []
    one = counting(reads)
    with one.one_pass():
        for _ in range(300):
            one._marks(1)
        one._marks(2)
    assert sorted(set(reads)) == [1, 2]
    assert len(reads) == 2


def test_without_a_pass_each_ask_reads() -> None:
    reads: list[int] = []
    one = counting(reads)
    for _ in range(3):
        one._marks(1)
    assert len(reads) == 3
    with one.one_pass():
        one._marks(1)
    one._marks(1)  # after the pass, as it is now
    assert len(reads) == 5


def test_a_pass_within_a_pass_is_the_same_pass() -> None:
    reads: list[int] = []
    one = counting(reads)
    with one.one_pass():
        one._marks(1)
        with one.one_pass():
            one._marks(1)
        one._marks(1)
    assert len(reads) == 1
    _ = _Library


def test_keep_up_reads_the_marks_once_for_all_its_folders(monkeypatch: Any) -> None:
    import contextlib

    reads: list[int] = []
    one = counting(reads)
    monkeypatch.setattr(LooseBook, "_there", lambda _s, _library, _fresh: _Library("", {}, []))
    monkeypatch.setattr(LooseBook, "stale", lambda _s, _library, _home=None: list(range(200)))
    monkeypatch.setattr(LooseBook, "refresh", lambda s, n, **_k: s._marks(1).of(str(n)))
    one.proposals = SimpleNamespace(together=contextlib.nullcontext)  # type: ignore[assignment]
    one.keep_up({"id": 1})
    assert len(reads) == 1


def test_a_pass_looks_at_what_the_library_has_once(monkeypatch: Any) -> None:
    reads: list[int] = []
    one = counting([])
    one.libraries = SimpleNamespace(landing=lambda library: {"id": 2}, summed=lambda _n: "")  # type: ignore[assignment]

    def read(_s: Any, _l: Any, _h: Any, number: int, _k: Any) -> _Library:
        reads.append(number)
        return _Library("", {}, [])

    monkeypatch.setattr(LooseBook, "_read_there", read)
    with one.one_pass():
        for _ in range(50):
            one._there({"id": 1}, True)
    assert reads == [1]
    one._there({"id": 1}, True)
    assert reads == [1, 1]
